"""Characterization tests for SceneReplica extraction from RenderLoop.

These tests verify scene management behavior: adding scenes, replacing them,
framing, dismissing, updating, and clearing.  They test SceneReplica directly
as a pure state machine — no ImGui, no sockets, no RenderLoop.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import pytest

from punt_lux.display.evictions import Evictions
from punt_lux.display.pending_interactions import PendingInteractions
from punt_lux.display.replica import SceneReplica, WidgetState
from punt_lux.display.replica.popup_ledger import PopupLedger, PopupState
from punt_lux.display.replica.retired_elements import RetiredElements
from punt_lux.wire.model import (
    ButtonElement,
    SceneMessage,
    SeparatorElement,
    TableElement,
    TextElement,
)
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.identity import HubId
from punt_lux.wire.model.messages.remote_invocation import RemoteEventHandlerInvocation

if TYPE_CHECKING:
    from collections.abc import Callable

_HUB_A = HubId("hub-a.invalid", 1)
_HUB_B = HubId("hub-b.invalid", 2)
_HUB_C = HubId("hub-c.invalid", 3)


def _make_scene(
    scene_id: str = "s1",
    *,
    frame_id: str | None = None,
    frame_title: str | None = None,
    frame_size: tuple[int, int] | None = None,
    frame_flags: dict[str, bool] | None = None,
    frame_layout: str | None = None,
    frame_owner_facts: tuple[tuple[str, str], ...] | None = None,
    frame_scope_label: str | None = None,
    elements: list[object] | None = None,
    title: str | None = None,
) -> SceneMessage:
    """Build a SceneMessage, self-framing by its scene id when no frame is named.

    Every scene is framed — the Hub synthesizes ``frame_id = scene_id`` at the
    render boundary when a caller names none — so the default here mirrors that.
    """
    if elements is None:
        elements = [
            TextElement(id="t1", content="Hello", style="heading"),
            ButtonElement(id="b1", label="Click"),
            SeparatorElement(),
        ]
    return SceneMessage(
        id=scene_id,
        elements=elements,  # type: ignore[arg-type]
        frame_id=frame_id if frame_id is not None else scene_id,
        frame_title=frame_title,
        frame_size=frame_size,
        frame_flags=frame_flags,
        frame_layout=frame_layout,  # type: ignore[arg-type]
        frame_owner_facts=frame_owner_facts,
        frame_scope_label=frame_scope_label,
        title=title,
    )


def _make_manager(
    popups: PopupLedger | None = None,
) -> tuple[SceneReplica, list[list[str]]]:
    """Create a SceneReplica with captured stale-id callbacks.

    Returns (manager, stale_calls) where stale_calls collects every
    call to the on_scene_replaced callback.
    """
    stale_calls: list[list[str]] = []

    def on_replaced(stale_ids: RetiredElements) -> None:
        stale_calls.append(sorted(stale_ids.ids))

    mgr = SceneReplica(popups=popups or PopupLedger(), on_scene_replaced=on_replaced)
    return mgr, stale_calls


class TestEmptyPushIsRemoval:
    """An empty element push is a scene removal — the intended semantics.

    ``show(scene_id, [])`` dismisses the scene rather than leaving an empty window;
    a scene whose tree still holds an element (a zero-row table is one
    ``TableElement``) is kept. Documents the boundary so the direct-empty-show
    change stays deliberate and the beads zero-rows case stays safe.
    """

    def test_empty_element_push_dismisses_the_scene(self) -> None:
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(_make_scene("s1"), owner_fd=10)
        assert mgr.resolve_scene("s1") is not None

        mgr.handle_framed_scene(_make_scene("s1", elements=[]), owner_fd=10)
        assert mgr.resolve_scene("s1") is None  # removed, not an empty husk

    def test_a_zero_row_table_is_not_a_removal(self) -> None:
        mgr, _ = _make_manager()
        table = TableElement(id="tbl", columns=["A"], rows=[])
        mgr.handle_framed_scene(_make_scene("s1", elements=[table]), owner_fd=10)
        assert mgr.resolve_scene("s1") is not None  # a TableElement is kept


# -------------------------------------------------------------------
# 1. test_handle_scene_new
# -------------------------------------------------------------------


class TestHandleSceneNew:
    def test_scene_appears_in_state(self) -> None:
        """A new scene populates its frame, order, active_tab, and widget state."""
        mgr, _ = _make_manager()
        scene = _make_scene()

        mgr.handle_framed_scene(scene, owner_fd=10)

        frame = mgr.frames["s1"]
        assert "s1" in frame.scenes
        assert frame.scene_order == ["s1"]
        assert frame.active_tab == "s1"
        assert isinstance(mgr.widget_state_for("s1"), WidgetState)


# -------------------------------------------------------------------
# 2. test_handle_scene_replace
# -------------------------------------------------------------------


class TestHandleSceneReplace:
    def test_replacement_overwrites_scene(self) -> None:
        """Sending a scene with the same id into its frame replaces the previous one."""
        mgr, stale_calls = _make_manager()
        first = _make_scene(elements=[TextElement(id="t1", content="First")])
        second = _make_scene(elements=[TextElement(id="t2", content="Second")])

        mgr.handle_framed_scene(first, owner_fd=10)
        mgr.handle_framed_scene(second, owner_fd=10)

        frame = mgr.frames["s1"]
        assert frame.scenes["s1"].elements[0].id == "t2"
        assert frame.scene_order == ["s1"]
        # on_scene_replaced called with stale IDs (t1 removed, t2 added)
        assert len(stale_calls) == 1
        assert "t1" in stale_calls[0]

    def test_replace_preserves_survivor_state_discards_stale(self) -> None:
        """A re-push keeps survivors' state and clears the departed's bare key.

        A narrow ``update`` re-pushes the whole root; each element that left the
        tree has its bare id key discarded so a re-added same-id element starts
        fresh. The default scene has ``t1`` and ``b1``; the replacement keeps
        ``t1`` (selection and its decorated table key survive) and drops ``b1``
        (bare key cleared). ``b1``'s table key embeds the id at the end, so it
        lingers until scene clear — cosmetic, never a functional break.
        """
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(_make_scene(), owner_fd=10)
        ws = mgr.widget_state_for("s1")
        assert ws is not None
        ws.set("t1", "survivor")
        ws.set("__tbl_sel_t1", 3)
        ws.set("b1", "stale")
        ws.set("__tbl_sel_b1", 5)

        replacement = _make_scene(elements=[TextElement(id="t1", content="New")])
        mgr.handle_framed_scene(replacement, owner_fd=10)

        assert ws.get("t1") == "survivor"
        assert ws.get("__tbl_sel_t1") == 3
        assert ws.get("b1") is None
        assert ws.get("__tbl_sel_b1") == 5

    def test_replace_retires_a_departed_popup_and_keeps_a_surviving_one(self) -> None:
        """A re-push drops the popup slots of elements that left, not the survivors'.

        A survivor whose close is in flight stays closing: the push that carries
        it is not the Hub's answer to the close.
        """
        popups = PopupLedger()
        mgr, _ = _make_manager(popups)
        mgr.handle_framed_scene(_make_scene(), owner_fd=10)
        scene = HubScopedKey(HubId.stub(), "s1")
        popups.slot(scene, "t1").close()
        popups.slot(scene, "b1").wait()

        mgr.handle_framed_scene(
            _make_scene(elements=[TextElement(id="t1", content="New")]), owner_fd=10
        )

        assert popups.slot(scene, "t1").state is PopupState.CLOSING
        assert popups.slot(scene, "b1").state is PopupState.NONE

    def test_removing_a_scene_retires_its_popups(self) -> None:
        popups = PopupLedger()
        mgr, _ = _make_manager(popups)
        mgr.handle_framed_scene(_make_scene(), owner_fd=10)
        scene = HubScopedKey(HubId.stub(), "s1")
        popups.slot(scene, "t1").close()

        mgr.dispose_frame("s1")

        assert popups.slot(scene, "t1").state is PopupState.NONE

    def test_widget_state_for_a_scene_id_alone_finds_a_real_hubs_scene(self) -> None:
        """A queued interaction names a scene id only; the Hub is not guessed.

        Guessing the stub Hub misses a scene a real Hub holds, so compensating a
        lost click reverted nothing in production.
        """
        mgr, _ = _make_manager()
        hub = HubId("hub.example.com", 4242)
        mgr.handle_framed_scene(_make_scene(), owner_fd=10, hub=hub)

        assert mgr.widget_state_for("s1", HubId.stub()) is None
        assert mgr.widget_state_for("s1") is mgr.widget_state_for("s1", hub)
        assert mgr.widget_state_for("s1") is not None

    def test_an_interaction_finds_the_scene_in_the_hub_it_names_not_a_twin(
        self,
    ) -> None:
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(_make_scene(), owner_fd=10, hub=_HUB_A)
        mgr.handle_framed_scene(_make_scene(), owner_fd=11, hub=_HUB_B)
        event = RemoteEventHandlerInvocation(
            element_id="t",
            action="node_toggled",
            event_kind="node_toggled",
            scene_id="s1",
            hub_token=_HUB_B.wire_token,
        )

        state = mgr.widget_state_for("s1", hub_token=event.hub_token)
        assert state is mgr.widget_state_for("s1", _HUB_B)
        assert state is not mgr.widget_state_for("s1", _HUB_A)

    def test_an_interaction_naming_a_hub_with_no_such_scene_finds_nothing(self) -> None:
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(_make_scene(), owner_fd=10, hub=_HUB_A)
        event = RemoteEventHandlerInvocation(
            element_id="t",
            action="node_toggled",
            scene_id="s1",
            hub_token=_HUB_B.wire_token,
        )

        assert mgr.widget_state_for("s1", hub_token=event.hub_token) is None

    def test_replace_keeps_events_for_id_another_frame_still_holds(self) -> None:
        """Replacing a scene keeps events for an id a scene in another frame holds.

        A whole-root re-push drains the ids the replaced scene dropped — but only
        those no other framed scene holds. When a scene in a second frame shares an
        element id, replacing the first scene with content that drops that id must
        not report it stale: its queued events remain valid inside the other frame.
        """
        mgr, stale_calls = _make_manager()
        shared: list[object] = [ButtonElement(id="shared", label="Click")]
        mgr.handle_framed_scene(
            _make_scene(scene_id="s1", frame_id="f0", elements=shared), owner_fd=10
        )
        mgr.handle_framed_scene(
            _make_scene(scene_id="s2", frame_id="f1", elements=shared), owner_fd=11
        )

        replacement = _make_scene(
            scene_id="s1", frame_id="f0", elements=[TextElement(id="t2", content="New")]
        )
        mgr.handle_framed_scene(replacement, owner_fd=10)

        drained = [sid for call in stale_calls for sid in call]
        assert "shared" not in drained

    def test_replace_drains_id_no_other_scene_holds(self) -> None:
        """A dropped id held by no other scene is drained on replacement.

        The survivor-aware control for the shared-id case: with only one scene
        holding the id, replacing that scene away must drain its queued events.
        """
        mgr, stale_calls = _make_manager()
        mgr.handle_framed_scene(
            _make_scene(
                scene_id="s1", elements=[ButtonElement(id="only", label="Click")]
            ),
            owner_fd=10,
        )

        replacement = _make_scene(
            scene_id="s1", elements=[TextElement(id="t2", content="New")]
        )
        mgr.handle_framed_scene(replacement, owner_fd=10)

        drained = [sid for call in stale_calls for sid in call]
        assert "only" in drained

    def test_replace_resets_honoured_but_keeps_survivor_state(self) -> None:
        """A re-push resets echo-suppression bookkeeping, keeps user state.

        A surviving tab bar's ``:active_honoured`` key is per-render-session
        bookkeeping: it must reset so the first post-re-push frame re-honours the
        Hub-authoritative active tab instead of reading a stale value and firing a
        spurious ``TabChanged``. The survivor's selection state is untouched.
        """
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(_make_scene(), owner_fd=10)
        ws = mgr.widget_state_for("s1")
        assert ws is not None
        ws.set(f"t1{WidgetState.HONOURED_SUFFIX}", "tab-2")
        ws.set("__tbl_sel_t1", 3)

        replacement = _make_scene(elements=[TextElement(id="t1", content="New")])
        mgr.handle_framed_scene(replacement, owner_fd=10)

        assert ws.get(f"t1{WidgetState.HONOURED_SUFFIX}") is None
        assert ws.get("__tbl_sel_t1") == 3


# -------------------------------------------------------------------
# 3. test_handle_framed_scene
# -------------------------------------------------------------------


class TestHandleFramedScene:
    def test_frame_created_with_scene(self) -> None:
        """A SceneMessage with frame_id creates a Frame containing the scene."""
        mgr, _ = _make_manager()
        scene = _make_scene(frame_id="f1", frame_title="My Frame")

        mgr.handle_framed_scene(scene, owner_fd=10)

        assert "f1" in mgr.frames
        frame = mgr.frames["f1"]
        assert frame.heading.title == "My Frame"
        assert "s1" in frame.scenes
        assert frame.scene_order == ["s1"]
        assert mgr.scene_to_frame["s1"] == "f1"
        assert mgr.scene_to_owner["s1"] == 10
        # N1: born on screen, and that is all. A push is a notification, not a
        # window-raise, so nothing asks for focus.
        assert frame.is_on_screen is True
        assert mgr.consume_focus("f1") is False

    def test_second_scene_joins_frame(self) -> None:
        """A second scene with the same frame_id is added to the frame."""
        mgr, _ = _make_manager()
        s1 = _make_scene(scene_id="s1", frame_id="f1", frame_title="Frame")
        s2 = _make_scene(scene_id="s2", frame_id="f1")

        mgr.handle_framed_scene(s1, owner_fd=10)
        mgr.handle_framed_scene(s2, owner_fd=11)

        frame = mgr.frames["f1"]
        assert set(frame.scenes.keys()) == {"s1", "s2"}
        assert frame.scene_order == ["s1", "s2"]
        assert frame.owner_fds == {10, 11}
        # N2: it joins the strip; the visibility, the focus and the user's tab
        # are all left where they were.
        assert frame.is_on_screen is True
        assert frame.active_tab == "s1"
        assert mgr.consume_focus("f1") is False


# -------------------------------------------------------------------
# 4. test_dismiss_scene
# -------------------------------------------------------------------


class TestDismissScene:
    def test_cleanup_and_next_tab_selection(self) -> None:
        """Dismissing a scene from a frame removes its state and re-picks the tab."""
        mgr, _ = _make_manager()
        frame_id = "f1"
        for sid in ("s1", "s2", "s3"):
            mgr.handle_framed_scene(
                _make_scene(scene_id=sid, frame_id=frame_id), owner_fd=10
            )
        frame = mgr.frames[frame_id]
        frame.active_tab = "s2"

        empty = mgr.dismiss_framed_scene(frame, "s2")

        assert empty is False
        assert "s2" not in frame.scenes
        assert "s2" not in frame.scene_order
        assert mgr.widget_state_for("s2") is None
        # The dismissed active tab yields to the frame's first remaining scene.
        assert frame.active_tab == "s1"

    def test_dismiss_last_scene_empties_the_frame(self) -> None:
        """Dismissing the only scene reports the frame empty and clears its tab."""
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(_make_scene(), owner_fd=10)
        frame = mgr.frames["s1"]

        empty = mgr.dismiss_framed_scene(frame, "s1")

        assert empty is True
        assert frame.active_tab is None
        assert len(frame.scenes) == 0

    def test_shared_id_across_frames_survives_one_dismissal(self) -> None:
        """Dismissing a scene keeps events for an id a scene in another frame holds.

        Stale-event draining keys on element id alone. When two scenes in separate
        frames share an element id, dismissing one must not report that id stale —
        the other frame's queued events remain valid.
        """
        mgr, stale_calls = _make_manager()
        shared: list[object] = [ButtonElement(id="shared", label="Click")]
        mgr.handle_framed_scene(
            _make_scene(scene_id="s1", frame_id="f0", elements=shared), owner_fd=10
        )
        mgr.handle_framed_scene(
            _make_scene(scene_id="s2", frame_id="f1", elements=shared), owner_fd=11
        )

        mgr.dismiss_framed_scene(mgr.frames["f0"], "s1")

        drained = [sid for call in stale_calls for sid in call]
        assert "shared" not in drained


# -------------------------------------------------------------------
# 5. dispose_frame and close — one method that was two operations
# -------------------------------------------------------------------


class TestDisposeFrame:
    """The content half: the client says its content is gone, so it goes."""

    def test_frame_and_scene_state_cleaned(self) -> None:
        """Disposing a frame removes the frame and all its scenes."""
        mgr, _ = _make_manager()
        s1 = _make_scene(scene_id="s1", frame_id="f1", frame_title="Frame")
        s2 = _make_scene(scene_id="s2", frame_id="f1")

        mgr.handle_framed_scene(s1, owner_fd=10)
        mgr.handle_framed_scene(s2, owner_fd=10)

        stale_ids = mgr.dispose_frame("f1")

        assert "f1" not in mgr.frames
        assert "s1" not in mgr.scene_to_frame
        assert "s2" not in mgr.scene_to_frame
        assert mgr.widget_state_for("s1") is None
        assert mgr.widget_state_for("s2") is None
        assert "s1" not in mgr.scene_to_owner
        assert "s2" not in mgr.scene_to_owner
        # stale_ids should include element ids from the dismissed scenes
        assert len(stale_ids) > 0

    def test_dispose_nonexistent_frame(self) -> None:
        """Disposing a frame that doesn't exist returns empty stale list."""
        mgr, _ = _make_manager()
        stale_ids = mgr.dispose_frame("no-such-frame")
        assert stale_ids == []

    def test_focus_frame_cleared(self) -> None:
        """If the disposed frame was focused, its focus request is cleared."""
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(_make_scene(scene_id="s1", frame_id="f1"), owner_fd=10)
        mgr.request_focus("f1")

        mgr.dispose_frame("f1")

        assert mgr.consume_focus("f1") is False

    def test_a_docked_frame_is_disposed_like_any_other(self) -> None:
        """D7 — the husk rule ignores visibility, so a docked frame is not a leak.

        Putting a window away is not a claim on its content: when the client
        takes that content back, the frame goes with it whatever the user had
        made of it, and the ids return to never-seen.
        """
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(_make_scene(scene_id="s1", frame_id="f1"), owner_fd=10)
        mgr.minimize("f1")

        mgr.dispose_frame("f1")

        assert "f1" not in mgr.frames
        assert "s1" not in mgr.scene_to_frame
        assert mgr.widget_state_for("s1") is None

    def test_an_empty_push_disposes_a_docked_frames_last_scene(self) -> None:
        """D7 through the real entry point: the Hub blanks a scene the user docked."""
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(_make_scene(scene_id="s1", frame_id="f1"), owner_fd=10)
        mgr.minimize("f1")

        mgr.handle_framed_scene(
            _make_scene(scene_id="s1", frame_id="f1", elements=[]), owner_fd=10
        )

        assert "f1" not in mgr.frames
        assert mgr.resolve_scene("s1") is None

    def test_a_frame_id_reused_after_a_disposal_is_genuinely_new(self) -> None:
        """The user's minimize applied to a frame that no longer exists."""
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(_make_scene(scene_id="s1", frame_id="f1"), owner_fd=10)
        mgr.minimize("f1")
        mgr.dispose_frame("f1")

        mgr.handle_framed_scene(_make_scene(scene_id="s1", frame_id="f1"), owner_fd=10)

        assert mgr.frames["f1"].is_on_screen is True


class TestMinimize:
    """The visibility half: the user docked a window, which says nothing about content.

    Every assertion here is one half of the split — what minimizing does *not* do
    is as much the point as what it does.
    """

    def test_a_docked_frame_stays_in_the_book_holding_its_scenes(self) -> None:
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(_make_scene(scene_id="s1", frame_id="f1"), owner_fd=10)

        mgr.minimize("f1")

        assert mgr.frames["f1"].is_docked is True
        assert mgr.resolve_scene("s1") is not None

    def test_the_scene_ids_are_not_forgotten(self) -> None:
        """X3 — "known" survives a minimize. This is bug B's mechanism, not its symptom.

        If minimizing still called ``forget_scene`` the id would return to *unseen*
        and the next background push would read as an arrival.
        """
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(_make_scene(scene_id="s1", frame_id="f1"), owner_fd=10)

        mgr.minimize("f1")

        assert mgr.scene_to_frame["s1"] == "f1"
        assert mgr.scene_to_owner["s1"] == 10

    def test_widget_state_survives_a_minimize(self) -> None:
        """X4 — scroll, selection and half-typed text survive a minimize.

        The user put the window away; they did not throw its contents out.
        """
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(_make_scene(scene_id="s1", frame_id="f1"), owner_fd=10)
        ws = mgr.widget_state_for("s1")
        assert ws is not None
        ws.set("input_x", "half-typed")
        ws.set("__tbl_sel_t1", 3)

        mgr.minimize("f1")

        assert mgr.widget_state_for("s1") is ws
        assert ws.get("input_x") == "half-typed"
        assert ws.get("__tbl_sel_t1") == 3

    def test_minimizing_notifies_no_stale_element_ids(self) -> None:
        """X5 — nothing was replaced, so nothing is stale to anyone but this Display."""
        mgr, stale_calls = _make_manager()
        mgr.handle_framed_scene(_make_scene(scene_id="s1", frame_id="f1"), owner_fd=10)
        stale_calls.clear()

        mgr.minimize("f1")

        assert stale_calls == []

    def test_minimizing_leaves_the_active_tab_and_cascade_index_alone(self) -> None:
        """Nothing about a docked frame is destroyed; it is simply not painted."""
        mgr, _ = _make_manager()
        for sid in ("s1", "s2"):
            mgr.handle_framed_scene(_make_scene(scene_id=sid, frame_id="f1"), 10)
        frame = mgr.frames["f1"]
        frame.active_tab = "s2"
        cascade_index = frame.cascade_index

        mgr.minimize("f1")

        assert frame.active_tab == "s2"
        assert frame.cascade_index == cascade_index


class TestActiveSceneId:
    """The display's single 'current' scene is one it is actually showing."""

    def test_it_is_the_first_painted_frames_tab(self) -> None:
        mgr, _ = _make_manager()
        for fid, sid in (("f1", "s1"), ("f2", "s2")):
            mgr.handle_framed_scene(_make_scene(scene_id=sid, frame_id=fid), 10)

        assert mgr.active_scene_id == "s1"

    def test_it_skips_a_docked_frame(self) -> None:
        mgr, _ = _make_manager()
        for fid, sid in (("f1", "s1"), ("f2", "s2")):
            mgr.handle_framed_scene(_make_scene(scene_id=sid, frame_id=fid), 10)

        mgr.minimize("f1")

        assert mgr.active_scene_id == "s2"

    def test_it_is_none_when_nothing_is_painted(self) -> None:
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(_make_scene(scene_id="s1", frame_id="f1"), 10)

        mgr.minimize("f1")

        assert mgr.active_scene_id is None


# -------------------------------------------------------------------
# 7. test_upsert_scene_dedup
# -------------------------------------------------------------------


class TestUpsertSceneDedup:
    def test_scene_moves_between_frames(self) -> None:
        """Sending the same scene to a second frame removes it from the first."""
        mgr, _ = _make_manager()
        s1 = _make_scene(scene_id="s1", frame_id="f1", frame_title="First")
        mgr.handle_framed_scene(s1, owner_fd=10)

        assert "s1" in mgr.frames["f1"].scenes

        # Move s1 to frame f2
        s1_moved = _make_scene(scene_id="s1", frame_id="f2", frame_title="Second")
        mgr.handle_framed_scene(s1_moved, owner_fd=10)

        # s1 should be in f2, not f1
        assert "s1" in mgr.frames["f2"].scenes
        assert mgr.scene_to_frame["s1"] == "f2"
        # f1 was the only scene — closing it should remove the frame
        assert "f1" not in mgr.frames


class TestAPushNeverWritesVisibility:
    """A content event never writes visibility — the whole of DES-065 R8.

    The user owns where a frame is and which tab is showing. A push is a
    notification: whether the scene is brand new to the frame or the tenth
    repaint of one already there, it may not pull a docked frame back up, reopen
    a window the user shut, take focus from where they are working, or move them
    off the tab they chose.

    The cross product of *is the scene new* against *what the user made of the
    frame* is written out rather than sampled, because the uniformity of the
    answer --- nothing changes, in every cell --- is the rule itself.
    """

    def test_a_replace_leaves_a_docked_frame_docked(self) -> None:
        """R2."""
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(_make_scene(frame_id="f1"), owner_fd=10)
        mgr.minimize("f1")

        mgr.handle_framed_scene(_make_scene(frame_id="f1"), owner_fd=10)

        assert mgr.frames["f1"].is_docked is True
        assert mgr.consume_focus("f1") is False

    def test_a_label_moving_resend_leaves_a_docked_frame_docked(self) -> None:
        """DES-088: a label is content; it never moves placement or visibility."""
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(
            _make_scene(frame_id="f1", frame_scope_label="lux (2)"), owner_fd=10
        )
        frame = mgr.frames["f1"]
        cascade, tab = frame.cascade_index, frame.active_tab
        mgr.minimize("f1")

        mgr.handle_framed_scene(
            _make_scene(frame_id="f1", frame_scope_label="lux"), owner_fd=10
        )

        assert frame.heading.scope_label == "lux"
        assert frame.is_docked is True
        assert (frame.cascade_index, frame.active_tab) == (cascade, tab)
        assert mgr.consume_focus("f1") is False

    def test_a_push_after_a_minimize_is_a_repeat_not_an_arrival(self) -> None:
        """R5 — bug B's mechanism, and the one assertion that cannot pass by accident.

        Minimizing does not forget the scene, so the same id pushed again is a
        repaint of something known rather than an arrival. If ``minimize`` still
        called ``forget_scene``, this push would take the ``is_new`` branch and
        the frame would come back on screen.
        """
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(_make_scene(scene_id="s1", frame_id="f1"), owner_fd=10)
        frame = mgr.frames["f1"]
        mgr.minimize("f1")

        mgr.handle_framed_scene(_make_scene(scene_id="s1", frame_id="f1"), owner_fd=10)

        assert frame.is_docked is True
        assert frame.scene_order == ["s1"], "the id was re-added, so it read as new"
        assert mgr.consume_focus("f1") is False

    def test_a_new_scene_leaves_a_docked_frame_docked(self) -> None:
        """N3 — the partition that used to assert the opposite by name."""
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(_make_scene(scene_id="s1", frame_id="f1"), 10)
        mgr.minimize("f1")

        mgr.handle_framed_scene(_make_scene(scene_id="s2", frame_id="f1"), 10)

        assert mgr.frames["f1"].is_docked is True
        assert mgr.consume_focus("f1") is False
        assert mgr.frames["f1"].active_tab == "s1"
        assert "s2" in mgr.frames["f1"].scenes, "the scene still arrived, unseen"

    def test_a_replace_leaves_the_foreground_frame_focused(self) -> None:
        """F3 — no content event ever leaves a focus request, whoever held it."""
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(_make_scene(scene_id="board", frame_id="f1"), 10)
        mgr.handle_framed_scene(_make_scene(scene_id="notes", frame_id="f2"), 10)
        mgr.raise_frame("f2")  # the user put f2 in front

        mgr.handle_framed_scene(_make_scene(scene_id="board", frame_id="f1"), 10)

        assert mgr.consume_focus("f1") is False
        assert mgr.consume_focus("f2") is True

    def test_no_push_ever_leaves_a_focus_request(self) -> None:
        """F3 over the whole cross product: new frame, new scene, and repeat alike."""
        mgr, _ = _make_manager()

        mgr.handle_framed_scene(_make_scene(scene_id="s1", frame_id="f1"), 10)
        assert mgr.consume_focus("f1") is False

        mgr.handle_framed_scene(_make_scene(scene_id="s2", frame_id="f1"), 10)
        assert mgr.consume_focus("f1") is False

        mgr.handle_framed_scene(_make_scene(scene_id="s1", frame_id="f1"), 10)
        assert mgr.consume_focus("f1") is False

    def test_a_replace_leaves_the_tab_the_user_picked(self) -> None:
        """R4."""
        mgr, _ = _make_manager()
        for sid in ("s1", "s2"):
            mgr.handle_framed_scene(_make_scene(scene_id=sid, frame_id="f1"), 10)
        frame = mgr.frames["f1"]
        frame.active_tab = "s1"  # the user clicked back to the first tab

        mgr.handle_framed_scene(_make_scene(scene_id="s2", frame_id="f1"), 10)

        assert frame.active_tab == "s1"

    def test_a_new_scene_does_not_take_the_tab_from_the_user(self) -> None:
        """N2 / F2 — a selection is user-owned, in the same category as visibility.

        A second scene arriving in a frame the user is reading joins the strip;
        it does not pull them off what they were looking at.
        """
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(_make_scene(scene_id="s1", frame_id="f1"), 10)
        frame = mgr.frames["f1"]

        mgr.handle_framed_scene(_make_scene(scene_id="s2", frame_id="f1"), 10)

        assert frame.active_tab == "s1"
        assert frame.scene_order == ["s1", "s2"]

    def test_a_frames_first_scene_does_take_the_tab(self) -> None:
        """N5 — the one legitimate tab write from content: there was no selection."""
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(_make_scene(scene_id="s1", frame_id="f1"), 10)

        assert mgr.frames["f1"].active_tab == "s1"

    def test_a_scene_moving_frames_writes_neither_frames_visibility(self) -> None:
        """R6 — a content-to-content relocation is still a content event."""
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(_make_scene(scene_id="keep", frame_id="f1"), 10)
        mgr.handle_framed_scene(_make_scene(scene_id="s1", frame_id="f1"), 10)
        mgr.handle_framed_scene(_make_scene(scene_id="other", frame_id="f2"), 10)
        mgr.minimize("f1")
        mgr.minimize("f2")

        mgr.handle_framed_scene(_make_scene(scene_id="s1", frame_id="f2"), 10)

        assert mgr.frames["f1"].is_docked is True
        assert mgr.frames["f2"].is_docked is True
        assert mgr.consume_focus("f2") is False

    def test_a_raise_survives_the_next_background_push(self) -> None:
        """A6 — the push does not undo the gesture, in either direction."""
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(_make_scene(scene_id="s1", frame_id="f1"), 10)
        mgr.minimize("f1")
        mgr.raise_frame("f1")
        mgr.consume_focus("f1")

        mgr.handle_framed_scene(_make_scene(scene_id="s1", frame_id="f1"), 10)

        assert mgr.frames["f1"].is_on_screen is True


# -------------------------------------------------------------------
# 8. test_clear_all
# -------------------------------------------------------------------


class TestClearAll:
    def test_everything_empty(self) -> None:
        """clear_all empties all scene-related state."""
        mgr, _ = _make_manager()

        mgr.handle_framed_scene(_make_scene(scene_id="s1", frame_id="f0"), owner_fd=10)
        mgr.handle_framed_scene(
            _make_scene(scene_id="s2", frame_id="f1", frame_title="Frame"), owner_fd=10
        )

        mgr.clear_all()

        assert len(mgr.frames) == 0
        assert mgr.scene_count == 0
        assert len(mgr.scene_to_frame) == 0
        assert len(mgr.scene_to_owner) == 0
        assert mgr.widget_state_count == 0

    def test_owner_facts_are_cleared_too(self) -> None:
        """Its own contract says "and associated state" -- owner facts included.

        Without this, a frame id reused after Clear All inherits the pre-clear
        snapshot: the departure guarantee (never blank on a None push) then
        resurfaces stale facts as if they were current.
        """
        mgr, _ = _make_manager()
        rows = (("Client", "lux"), ("Kind", "agent"))
        mgr.handle_framed_scene(
            _make_scene(scene_id="s1", frame_id="f0", frame_owner_facts=rows),
            owner_fd=10,
        )

        mgr.clear_all()
        mgr.handle_framed_scene(
            _make_scene(scene_id="s1", frame_id="f0", frame_owner_facts=None),
            owner_fd=10,
        )

        assert mgr.owner_facts_for("f0") is None

    def test_clear_all_idempotent(self) -> None:
        """Calling clear_all on empty state does not fail."""
        mgr, _ = _make_manager()
        mgr.clear_all()
        assert len(mgr.frames) == 0


class TestWidgetStateDiscardFor:
    def test_discards_only_the_exact_id_key(self) -> None:
        """``discard_for`` drops the removed element's own bare-id key only."""
        ws = WidgetState()
        ws.set("btn", "bare")

        ws.discard_for("btn")

        assert ws.get("btn") is None

    def test_leaves_underscore_survivor_state_intact(self) -> None:
        """Removing ``btn`` never wipes survivor ``btn_ok`` — bare AND decorated."""
        ws = WidgetState()
        ws.set("btn", "gone")
        ws.set("btn_ok", "keep")
        ws.set("btn_ok__open", True)
        ws.set("__tbl_sel_btn_ok", 7)

        ws.discard_for("btn")

        assert ws.get("btn") is None
        assert ws.get("btn_ok") == "keep"
        assert ws.get("btn_ok__open") is True
        assert ws.get("__tbl_sel_btn_ok") == 7

    def test_leaves_other_elements_untouched(self) -> None:
        """Discarding one id keeps a token-adjacent id's state — ``t1`` vs ``t10``."""
        ws = WidgetState()
        ws.set("t1", "gone")
        ws.set("__tbl_sel_t10", 9)
        ws.set("t10__open", True)

        ws.discard_for("t1")

        assert ws.get("t1") is None
        assert ws.get("__tbl_sel_t10") == 9
        assert ws.get("t10__open") is True

    def test_empty_id_is_a_noop(self) -> None:
        """An empty id (a separator has none) discards nothing."""
        ws = WidgetState()
        ws.set("__tbl_sel_t1", 1)

        ws.discard_for("")

        assert ws.get("__tbl_sel_t1") == 1

    def test_clears_the_honoured_echo_suppression_key(self) -> None:
        """Removing an id clears its ``:active_honoured`` key.

        A re-added same-id tab bar must not inherit the departed one's honoured
        active tab, or its first frame would read a stale value instead of
        re-honouring the Hub selection.
        """
        ws = WidgetState()
        ws.set(f"tb{WidgetState.HONOURED_SUFFIX}", "tab-2")

        ws.discard_for("tb")

        assert ws.get(f"tb{WidgetState.HONOURED_SUFFIX}") is None

    def test_clears_the_pending_fire_suppression_key(self) -> None:
        """Removing an id clears its ``:active_pending`` key.

        The pending slot suppresses a re-fire through the click-to-re-push
        window. A re-added same-id tab bar must start with no outstanding fire,
        or a genuine first click could be swallowed as already-pending.
        """
        ws = WidgetState()
        ws.set(f"tb{WidgetState.PENDING_SUFFIX}", "tab-2")

        ws.discard_for("tb")

        assert ws.get(f"tb{WidgetState.PENDING_SUFFIX}") is None

    def test_clears_the_header_open_pending_key(self) -> None:
        """Removing an id clears its ``:header_open_pending`` key.

        The slot holds the open state a ``HeaderToggled`` is outstanding for. A
        re-added same-id collapsing header must show the state the Hub declared
        for it, not a departed header's in-flight toggle.
        """
        ws = WidgetState()
        ws.set(f"h{WidgetState.HEADER_OPEN_PENDING_SUFFIX}", True)

        ws.discard_for("h")

        assert ws.get(f"h{WidgetState.HEADER_OPEN_PENDING_SUFFIX}") is None


class TestWidgetStateResetSessionSlots:
    def test_discards_every_honoured_key(self) -> None:
        """``reset_session_slots`` forgets every tab bar's last force-selected tab."""
        ws = WidgetState()
        ws.set(f"tb1{WidgetState.HONOURED_SUFFIX}", "a")
        ws.set(f"tb2{WidgetState.HONOURED_SUFFIX}", "b")

        ws.reset_session_slots()

        assert ws.get(f"tb1{WidgetState.HONOURED_SUFFIX}") is None
        assert ws.get(f"tb2{WidgetState.HONOURED_SUFFIX}") is None

    def test_discards_every_pending_key(self) -> None:
        """``reset_session_slots`` forgets every tab bar's outstanding-fire tab too.

        On a re-push the Hub becomes authoritative again, so the pending slot
        that suppressed the click-to-re-push window must clear — otherwise it
        would keep gagging a genuine switch after the window has closed.
        """
        ws = WidgetState()
        ws.set(f"tb1{WidgetState.PENDING_SUFFIX}", "a")
        ws.set(f"tb2{WidgetState.PENDING_SUFFIX}", "b")

        ws.reset_session_slots()

        assert ws.get(f"tb1{WidgetState.PENDING_SUFFIX}") is None
        assert ws.get(f"tb2{WidgetState.PENDING_SUFFIX}") is None

    def test_discards_every_header_open_key(self) -> None:
        """``reset_session_slots`` forgets every header's optimistic open flag.

        The re-push carries the Hub's answer, so the value a ``HeaderToggled``
        was fired for must stop winning — that is what lets a toggle the Hub
        rejects pull the display back instead of stranding it.
        """
        ws = WidgetState()
        ws.set(f"h1{WidgetState.HEADER_OPEN_PENDING_SUFFIX}", True)
        ws.set(f"h2{WidgetState.HEADER_OPEN_PENDING_SUFFIX}", False)

        ws.reset_session_slots()

        assert ws.get(f"h1{WidgetState.HEADER_OPEN_PENDING_SUFFIX}") is None
        assert ws.get(f"h2{WidgetState.HEADER_OPEN_PENDING_SUFFIX}") is None

    def test_preserves_user_transient_state(self) -> None:
        """Only session slots reset — selection, scroll, and text survive."""
        ws = WidgetState()
        ws.set(f"tb{WidgetState.HONOURED_SUFFIX}", "tab-1")
        ws.set(f"tb{WidgetState.PENDING_SUFFIX}", "tab-2")
        ws.set(f"h{WidgetState.HEADER_OPEN_PENDING_SUFFIX}", True)
        ws.set("__tbl_sel_tb", 4)
        ws.set("input_x", "half-typed")

        ws.reset_session_slots()

        assert ws.get(f"tb{WidgetState.HONOURED_SUFFIX}") is None
        assert ws.get(f"tb{WidgetState.PENDING_SUFFIX}") is None
        assert ws.get(f"h{WidgetState.HEADER_OPEN_PENDING_SUFFIX}") is None
        assert ws.get("__tbl_sel_tb") == 4
        assert ws.get("input_x") == "half-typed"


# -------------------------------------------------------------------
# Empty scene removes its frame — no husk frames (ruling 1)
# -------------------------------------------------------------------


class TestEmptySceneRemovesFrame:
    """An emptied scene push removes the frame; content and frame vanish together."""

    def test_empty_framed_scene_closes_its_only_frame(self) -> None:
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(
            _make_scene(
                scene_id="s1",
                frame_id="f1",
                elements=[TextElement(id="t1", content="Hi")],
            ),
            owner_fd=10,
        )
        assert "f1" in mgr.frames

        # The Hub emptied the scene and blanked it — an empty framed push.
        mgr.handle_framed_scene(
            _make_scene(scene_id="s1", frame_id="f1", elements=[]),
            owner_fd=10,
        )
        assert "f1" not in mgr.frames  # gone, not a husk
        assert "s1" not in mgr.scene_to_frame
        assert mgr.resolve_scene("s1") is None

    def test_empty_framed_scene_keeps_a_frame_holding_other_scenes(self) -> None:
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(
            _make_scene(
                scene_id="s1",
                frame_id="f1",
                elements=[TextElement(id="t1", content="A")],
            ),
            owner_fd=10,
        )
        mgr.handle_framed_scene(
            _make_scene(
                scene_id="s2",
                frame_id="f1",
                elements=[TextElement(id="t2", content="B")],
            ),
            owner_fd=10,
        )
        mgr.handle_framed_scene(
            _make_scene(scene_id="s1", frame_id="f1", elements=[]),
            owner_fd=10,
        )
        assert "f1" in mgr.frames  # survives — s2 still holds it
        assert mgr.resolve_scene("s1") is None
        assert mgr.resolve_scene("s2") is not None

    def test_empty_framed_scene_for_an_absent_frame_is_a_noop(self) -> None:
        mgr, _ = _make_manager()
        # No frame ever created; an empty push must not raise or create one.
        mgr.handle_framed_scene(
            _make_scene(scene_id="s1", frame_id="f1", elements=[]),
            owner_fd=10,
        )
        assert "f1" not in mgr.frames


class TestPurgeScenes:
    """DES-068's manifest-driven purge -- every ghost scene, not frame."""

    @staticmethod
    def _held(mgr: SceneReplica, scene_id: str, hub: HubId) -> bool:
        return mgr.widget_state_for(scene_id, hub) is not None

    def test_a_scene_outside_the_manifest_is_purged(self) -> None:
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(
            _make_scene(scene_id="s1", frame_id="f1"), owner_fd=10, hub=_HUB_A
        )

        mgr.departure.sweep.run(_HUB_A, frozenset(), frozenset({_HUB_A}))

        assert not self._held(mgr, "s1", _HUB_A)

    def test_a_scene_named_in_the_manifest_is_kept(self) -> None:
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(
            _make_scene(scene_id="s1", frame_id="f1"), owner_fd=10, hub=_HUB_A
        )

        mgr.departure.sweep.run(_HUB_A, frozenset({"s1"}), frozenset({_HUB_A}))

        assert self._held(mgr, "s1", _HUB_A)

    def test_another_live_hubs_scene_is_never_purged(self) -> None:
        """The collision-safe property: Hub A's manifest never disowns Hub B's."""
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(
            _make_scene(scene_id="s1", frame_id="f1"), owner_fd=10, hub=_HUB_A
        )
        mgr.handle_framed_scene(
            _make_scene(scene_id="s1", frame_id="f2"), owner_fd=11, hub=_HUB_B
        )

        # Hub A's own manifest is empty -- it disowns its own s1, never Hub B's.
        mgr.departure.sweep.run(_HUB_A, frozenset(), frozenset({_HUB_A, _HUB_B}))

        assert (self._held(mgr, "s1", _HUB_A), self._held(mgr, "s1", _HUB_B)) == (
            False,
            True,
        )

    def test_a_mixed_frame_loses_only_its_ghost_scene(self) -> None:
        """Per-scene: a manifested scene shields its frame, not its ghost sibling."""
        mgr, _ = _make_manager()
        for scene_id in ("s1", "s2"):
            mgr.handle_framed_scene(
                _make_scene(scene_id=scene_id, frame_id="f1"), owner_fd=10, hub=_HUB_A
            )

        mgr.departure.sweep.run(_HUB_A, frozenset({"s1"}), frozenset({_HUB_A}))

        assert (self._held(mgr, "s1", _HUB_A), self._held(mgr, "s2", _HUB_A)) == (
            True,
            False,
        )

    def test_an_orphaned_hubs_scene_is_swept_once_it_leaves_live_hubs(self) -> None:
        """A scene from a Hub no longer connected is swept like any other."""
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(
            _make_scene(scene_id="s1", frame_id="f1"), owner_fd=10, hub=_HUB_A
        )

        # Hub B's manifest reconciles; Hub A is no longer among the live Hubs.
        mgr.departure.sweep.run(_HUB_B, frozenset(), frozenset({_HUB_B}))

        assert not self._held(mgr, "s1", _HUB_A)

    def test_orphan_sweep_ignores_an_unrelated_hubs_coincidentally_matching_manifest(
        self,
    ) -> None:
        """The two policies must not conflate: an orphan (dead-Hub) scene is
        swept unconditionally, never shielded merely because its local id
        happens to also appear in a live, unrelated Hub's own manifest."""
        mgr, _ = _make_manager()
        # Hub A (about to go dead) owns "s1" in frame "fA".
        mgr.handle_framed_scene(
            _make_scene(scene_id="s1", frame_id="fA"), owner_fd=10, hub=_HUB_A
        )
        # Hub C (live) independently owns its own, unrelated "s1" in frame "fC".
        mgr.handle_framed_scene(
            _make_scene(scene_id="s1", frame_id="fC"), owner_fd=12, hub=_HUB_C
        )

        # Hub C reconciles, naming its own "s1" -- A is no longer live.
        mgr.departure.sweep.run(_HUB_C, frozenset({"s1"}), frozenset({_HUB_C}))

        # A's orphan is swept regardless of C's manifest content; C's survives.
        assert (self._held(mgr, "s1", _HUB_A), self._held(mgr, "s1", _HUB_C)) == (
            False,
            True,
        )

    def test_widget_state_is_discarded_only_for_the_purged_scene(self) -> None:
        mgr, _ = _make_manager()
        for scene_id in ("s1", "s2"):
            mgr.handle_framed_scene(
                _make_scene(scene_id=scene_id, frame_id="f1"), owner_fd=10, hub=_HUB_A
            )

        mgr.departure.sweep.run(_HUB_A, frozenset({"s1"}), frozenset({_HUB_A}))

        assert mgr.widget_state_for("s2", _HUB_A) is None  # purged
        assert mgr.widget_state_for("s1", _HUB_A) is not None  # retained, untouched


class TestTwoHubsCollision:
    """W3's foundation: two Hubs minting the identical connection-scoped id must
    never merge, cross-dismiss, or bleed ownership into one another."""

    def test_frames_with_the_same_id_never_merge(self) -> None:
        """The literal defect: ``ensure()`` used to reuse Hub A's frame object
        for Hub B's push naming the identical frame id."""
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(
            _make_scene(scene_id="s1", frame_id="f1", frame_title="A's window"),
            owner_fd=10,
            hub=_HUB_A,
        )
        mgr.handle_framed_scene(
            _make_scene(scene_id="s2", frame_id="f1", frame_title="B's window"),
            owner_fd=11,
            hub=_HUB_B,
        )

        frame_a = mgr.frame("f1", _HUB_A)
        frame_b = mgr.frame("f1", _HUB_B)
        assert frame_a is not None
        assert frame_b is not None
        assert frame_a is not frame_b
        assert frame_a.heading.title == "A's window"
        assert frame_b.heading.title == "B's window"
        assert "s1" in frame_a.scenes
        assert "s2" not in frame_a.scenes
        assert "s2" in frame_b.scenes
        assert "s1" not in frame_b.scenes
        assert frame_a.owner_fds == {10}
        assert frame_b.owner_fds == {11}

    def test_hub_bs_empty_push_never_dismisses_hub_as_scene(self) -> None:
        """The killed fallback: an empty push resolved only within its own
        Hub, never falling back to a same-frame-id match on another Hub."""
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(
            _make_scene(scene_id="s1", frame_id="f1"), owner_fd=10, hub=_HUB_A
        )
        mgr.handle_framed_scene(
            _make_scene(scene_id="s1", frame_id="f1"), owner_fd=11, hub=_HUB_B
        )

        # Hub B empties a scene that, for Hub B, never had elements to begin
        # with -- an empty push naming an id Hub B never actually held.
        mgr.handle_framed_scene(
            _make_scene(scene_id="s1", frame_id="f1", elements=[]),
            owner_fd=11,
            hub=_HUB_B,
        )

        assert mgr.resolve_scene("s1") is not None  # Hub A's scene survives
        assert mgr.frame("f1", _HUB_A) is not None

    def test_a_second_hub_never_erases_the_firsts_agent_menus(self) -> None:
        """Finding #5's own claim: a second Hub's agent-menu push used to
        overwrite the whole flat tuple, erasing the first Hub's bar."""
        from tests.menu_doubles import make_menu_replica, wire_menu

        replica = make_menu_replica()
        replica.replace_agent_menus([wire_menu("A's Tools", [])], _HUB_A)
        replica.replace_agent_menus([wire_menu("B's Tools", [])], _HUB_B)

        labels = {m.label for m in replica.agent_menus}
        assert labels == {"A's Tools", "B's Tools"}


class TestFramesOnlyInvariant:
    """The unframed scene path is gone: every scene lives in a frame or nowhere."""

    def test_no_unframed_scene_api_remains(self) -> None:
        # Fork-completion: the unframed branch was removed, not shimmed. The
        # storage and its handlers must be absent, not merely unused.
        surface = set(dir(SceneReplica))
        removed = {"handle_scene", "dismiss_scene", "scenes", "scene_order"}
        assert removed.isdisjoint(surface), surface & removed

    def test_resolve_scene_is_none_for_an_absent_scene(self) -> None:
        mgr, _ = _make_manager()
        assert mgr.resolve_scene("ghost") is None

    def test_resolve_scene_reads_through_the_frame(self) -> None:
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(_make_scene(scene_id="s1", frame_id="f1"), owner_fd=10)
        resolved = mgr.resolve_scene("s1")
        assert resolved is not None
        assert resolved is mgr.frames["f1"].scenes["s1"]


class TestWidgetSnapshot:
    def test_returns_the_scenes_curated_widget_state(self) -> None:
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(_make_scene(scene_id="s1"), owner_fd=10)
        state = mgr.widget_state_for("s1")
        assert state is not None
        state.set("checkbox1", value=True)

        assert mgr.widget_snapshot("s1") == {"checkbox1": True}

    def test_returns_none_for_an_untracked_scene(self) -> None:
        mgr, _ = _make_manager()
        assert mgr.widget_snapshot("ghost") is None


class TestAllWidgetSnapshots:
    def test_returns_every_tracked_scenes_snapshot_keyed_by_id(self) -> None:
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(_make_scene(scene_id="s1"), owner_fd=10)
        mgr.handle_framed_scene(_make_scene(scene_id="s2"), owner_fd=10)
        state1 = mgr.widget_state_for("s1")
        state2 = mgr.widget_state_for("s2")
        assert state1 is not None
        assert state2 is not None
        state1.set("a", 1)
        state2.set("b", 2)

        assert mgr.all_widget_snapshots() == {"s1": {"a": 1}, "s2": {"b": 2}}

    def test_an_empty_replica_yields_an_empty_mapping(self) -> None:
        mgr, _ = _make_manager()
        assert mgr.all_widget_snapshots() == {}


class TestFramePresentations:
    def test_reports_each_frames_display_owned_facts(self) -> None:
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(_make_scene(scene_id="s1", frame_id="f1"), owner_fd=10)

        presentations = mgr.frame_presentations()

        assert presentations == [
            {
                "frame_id": "f1",
                "visibility": "on_screen",
                "active_tab": "s1",
                "cascade_index": 0,
            }
        ]

    def test_an_empty_replica_yields_no_frames(self) -> None:
        mgr, _ = _make_manager()
        assert mgr.frame_presentations() == []


class TestOwnerFactsAdoption:
    """The owner-facts snapshot lives on SceneReplica, not
    on Frame -- adopted from the same push that frames a scene, read by frame
    id, and pruned when its frame is disposed."""

    _ROWS = (("Client", "lux"), ("Kind", "agent"))

    def test_a_facts_bearing_push_populates_the_store(self) -> None:
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(_make_scene(frame_owner_facts=self._ROWS), owner_fd=10)
        assert mgr.owner_facts_for("s1") == self._ROWS

    def test_a_frame_with_no_facts_ever_sent_reads_none(self) -> None:
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(_make_scene(), owner_fd=10)
        assert mgr.owner_facts_for("s1") is None

    def test_a_later_none_push_preserves_the_cached_snapshot(self) -> None:
        # The departure guarantee: once the owning connection
        # departs, the Hub can no longer resolve its facts and sends None on
        # every subsequent push -- that must never blank what was cached
        # while the connection was still live.
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(_make_scene(frame_owner_facts=self._ROWS), owner_fd=10)

        mgr.handle_framed_scene(_make_scene(frame_owner_facts=None), owner_fd=10)

        assert mgr.owner_facts_for("s1") == self._ROWS

    def test_dispose_frame_prunes_its_owner_facts_entry(self) -> None:
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(_make_scene(frame_owner_facts=self._ROWS), owner_fd=10)

        mgr.dispose_frame("s1")

        assert mgr.owner_facts_for("s1") is None

    def test_a_frame_id_reused_after_disposal_starts_fresh_not_stale(self) -> None:
        """A pruned then reused frame id must never read the departed frame's
        snapshot -- the id genuinely names a new frame, not a resurrection."""
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(_make_scene(frame_owner_facts=self._ROWS), owner_fd=10)
        mgr.dispose_frame("s1")

        mgr.handle_framed_scene(_make_scene(frame_owner_facts=None), owner_fd=10)

        assert mgr.owner_facts_for("s1") is None


class TestOwnerFactsAcrossAnEmptyPush:
    """An empty push removes a scene, but it still carries the Hub's current
    canonical owner -- which may be a different connection once the senior
    scene is gone -- so a frame that survives the removal adopts those facts."""

    _OLD = (("Client", "departed"),)
    _NEW = (("Client", "survivor"),)

    def _two_scene_frame(self) -> SceneReplica:
        mgr, _ = _make_manager()
        for scene_id in ("s1", "s2"):
            mgr.handle_framed_scene(
                _make_scene(scene_id, frame_id="f", frame_owner_facts=self._OLD),
                owner_fd=10,
            )
        return mgr

    def test_the_removal_of_the_senior_scene_adopts_the_new_owners_facts(self) -> None:
        mgr = self._two_scene_frame()

        mgr.handle_framed_scene(
            _make_scene("s1", frame_id="f", elements=[], frame_owner_facts=self._NEW),
            owner_fd=10,
        )

        assert mgr.owner_facts_for("f") == self._NEW

    def test_the_removal_of_the_last_scene_leaves_no_entry_behind(self) -> None:
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(
            _make_scene("s1", frame_id="f", frame_owner_facts=self._OLD), owner_fd=10
        )

        mgr.handle_framed_scene(
            _make_scene("s1", frame_id="f", elements=[], frame_owner_facts=self._NEW),
            owner_fd=10,
        )

        assert mgr.owner_facts_for("f") is None

    def test_an_empty_push_for_a_scene_no_frame_holds_creates_no_entry(self) -> None:
        mgr, _ = _make_manager()

        mgr.handle_framed_scene(
            _make_scene(
                "ghost", frame_id="f", elements=[], frame_owner_facts=self._NEW
            ),
            owner_fd=10,
        )

        assert mgr.owner_facts_for("f") is None


class TestOwnerFactsAcrossSceneDeparture:
    """A scene that leaves a frame the others still hold takes its owner with it.

    The cached rows describe the frame's senior owner. Once the scene that owner
    stood for is gone the rows are not current, however the scene went, so they
    are replaced by what the Hub says about what remains, or forgotten -- which
    is not the owner *connection* departing, where the scenes stay and the Hub's
    ``None`` leaves the last-known snapshot standing.
    """

    _OLD = (("Client", "departed"),)
    _NEW = (("Client", "survivor"),)

    def _two_scene_frame(self) -> SceneReplica:
        mgr, _ = _make_manager()
        for scene_id in ("s1", "s2"):
            mgr.handle_framed_scene(
                _make_scene(scene_id, frame_id="f", frame_owner_facts=self._OLD),
                owner_fd=10,
            )
        return mgr

    def test_an_empty_push_without_facts_forgets_the_departed_owner(self) -> None:
        mgr = self._two_scene_frame()

        mgr.handle_framed_scene(
            _make_scene("s1", frame_id="f", elements=[], frame_owner_facts=None),
            owner_fd=10,
        )

        assert mgr.owner_facts_for("f") is None

    def test_a_manifest_purge_forgets_the_departed_owner(self) -> None:
        mgr = self._two_scene_frame()

        mgr.departure.sweep.run(
            HubId.stub(), frozenset({"s2"}), frozenset({HubId.stub()})
        )

        assert mgr.owner_facts_for("f") is None

    def test_a_closed_tab_forgets_the_departed_owner(self) -> None:
        mgr = self._two_scene_frame()

        mgr.departure.of_dismissal(mgr.frames["f"], "s1")

        assert mgr.owner_facts_for("f") is None

    def test_a_scene_moved_to_another_frame_forgets_the_old_frames_owner(self) -> None:
        mgr = self._two_scene_frame()

        mgr.handle_framed_scene(
            _make_scene("s1", frame_id="g", frame_owner_facts=self._NEW), owner_fd=10
        )

        assert (mgr.owner_facts_for("f"), mgr.owner_facts_for("g")) == (None, self._NEW)

    def test_a_departure_leaves_another_frames_owner_alone(self) -> None:
        mgr = self._two_scene_frame()
        mgr.handle_framed_scene(
            _make_scene("t1", frame_id="g", frame_owner_facts=self._NEW), owner_fd=11
        )

        mgr.departure.of_dismissal(mgr.frames["f"], "s1")

        assert mgr.owner_facts_for("g") == self._NEW

    def test_the_owner_connection_departing_still_keeps_the_last_snapshot(self) -> None:
        mgr = self._two_scene_frame()

        mgr.handle_framed_scene(
            _make_scene("s2", frame_id="f", frame_owner_facts=None), owner_fd=10
        )

        assert mgr.owner_facts_for("f") == self._OLD


class TestOwnerFactsHubScoping:
    """Two Hubs minting the identical frame id must never share one entry
    (frame_book.py already keys frames by ``HubScopedKey`` for exactly this
    collision; the owner-facts store must too)."""

    _ROWS_A = (("Client", "lux"), ("Kind", "agent"))
    _ROWS_B = (("Client", "quarry"), ("Kind", "cli"))

    def test_two_hubs_naming_the_same_frame_id_each_show_their_own_facts(self) -> None:
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(
            _make_scene(scene_id="s1", frame_id="main", frame_owner_facts=self._ROWS_A),
            owner_fd=10,
            hub=_HUB_A,
        )
        mgr.handle_framed_scene(
            _make_scene(scene_id="s2", frame_id="main", frame_owner_facts=self._ROWS_B),
            owner_fd=11,
            hub=_HUB_B,
        )

        assert mgr.owner_facts_for("main", _HUB_A) == self._ROWS_A
        assert mgr.owner_facts_for("main", _HUB_B) == self._ROWS_B

    def test_disposing_one_hubs_frame_does_not_wipe_the_others(self) -> None:
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(
            _make_scene(scene_id="s1", frame_id="main", frame_owner_facts=self._ROWS_A),
            owner_fd=10,
            hub=_HUB_A,
        )
        mgr.handle_framed_scene(
            _make_scene(scene_id="s2", frame_id="main", frame_owner_facts=self._ROWS_B),
            owner_fd=11,
            hub=_HUB_B,
        )

        mgr.dispose_frame("main", _HUB_A)

        assert mgr.owner_facts_for("main", _HUB_A) is None
        assert mgr.owner_facts_for("main", _HUB_B) == self._ROWS_B


class TestOwnerFactsSurviveAYoungerSceneLeaving:
    """The snapshot describes the frame's oldest scene: a younger scene leaving,
    by any path, leaves it be; the oldest leaving replaces it."""

    _SENIOR = (("Client", "senior"),)
    _NEXT = (("Client", "next-oldest"),)

    def _frame_of_two(self) -> SceneReplica:
        mgr, _ = _make_manager()
        for scene_id in ("s1", "s2"):
            mgr.handle_framed_scene(
                _make_scene(
                    scene_id=scene_id, frame_id="f", frame_owner_facts=self._SENIOR
                ),
                owner_fd=10,
                hub=_HUB_A,
            )
        return mgr

    def _facts(self, mgr: SceneReplica) -> tuple[tuple[str, str], ...] | None:
        return mgr.owner_facts_for("f", _HUB_A)

    def test_a_younger_scene_emptied_keeps_the_facts(self) -> None:
        mgr = self._frame_of_two()

        mgr.handle_framed_scene(
            _make_scene(scene_id="s2", frame_id="f", elements=[]),
            owner_fd=10,
            hub=_HUB_A,
        )

        assert self._facts(mgr) == self._SENIOR

    def test_a_younger_scene_moved_away_keeps_the_facts(self) -> None:
        mgr = self._frame_of_two()

        mgr.handle_framed_scene(
            _make_scene(scene_id="s2", frame_id="elsewhere"), owner_fd=10, hub=_HUB_A
        )

        assert self._facts(mgr) == self._SENIOR

    def test_a_younger_tab_closed_keeps_the_facts(self) -> None:
        mgr = self._frame_of_two()
        frame = mgr.frame("f", _HUB_A)
        assert frame is not None

        mgr.departure.of_dismissal(frame, "s2")

        assert self._facts(mgr) == self._SENIOR

    def test_a_younger_scene_purged_by_a_manifest_keeps_the_facts(self) -> None:
        mgr = self._frame_of_two()

        mgr.departure.sweep.run(_HUB_A, frozenset({"s1"}), frozenset({_HUB_A}))

        assert self._facts(mgr) == self._SENIOR

    def test_the_oldest_scene_emptied_adopts_the_facts_the_push_carries(self) -> None:
        mgr = self._frame_of_two()

        mgr.handle_framed_scene(
            _make_scene(
                scene_id="s1", frame_id="f", elements=[], frame_owner_facts=self._NEXT
            ),
            owner_fd=10,
            hub=_HUB_A,
        )

        assert self._facts(mgr) == self._NEXT

    def test_the_oldest_scene_moved_away_forgets_the_facts(self) -> None:
        mgr = self._frame_of_two()

        mgr.handle_framed_scene(
            _make_scene(scene_id="s1", frame_id="elsewhere"), owner_fd=10, hub=_HUB_A
        )

        assert self._facts(mgr) is None

    def test_the_oldest_tab_closed_forgets_the_facts(self) -> None:
        mgr = self._frame_of_two()
        frame = mgr.frame("f", _HUB_A)
        assert frame is not None

        mgr.departure.of_dismissal(frame, "s1")

        assert self._facts(mgr) is None

    def test_the_oldest_scene_purged_by_a_manifest_forgets_the_facts(self) -> None:
        mgr = self._frame_of_two()

        mgr.departure.sweep.run(_HUB_A, frozenset({"s2"}), frozenset({_HUB_A}))

        assert self._facts(mgr) is None

    def test_a_scene_moved_in_is_younger_than_the_scenes_already_there(self) -> None:
        # s3 enters "f" last (moved from "g"), so its leaving keeps the facts
        # even though it was shown before s2 ever was.
        mgr, _ = _make_manager()
        mgr.handle_framed_scene(
            _make_scene(scene_id="s3", frame_id="g"), owner_fd=10, hub=_HUB_A
        )
        for scene_id in ("s1", "s2"):
            mgr.handle_framed_scene(
                _make_scene(
                    scene_id=scene_id, frame_id="f", frame_owner_facts=self._SENIOR
                ),
                owner_fd=10,
                hub=_HUB_A,
            )
        mgr.handle_framed_scene(
            _make_scene(scene_id="s3", frame_id="f"), owner_fd=10, hub=_HUB_A
        )

        mgr.handle_framed_scene(
            _make_scene(scene_id="s3", frame_id="f", elements=[]),
            owner_fd=10,
            hub=_HUB_A,
        )

        assert self._facts(mgr) == self._SENIOR


def _drains_into(pending: PendingInteractions) -> Callable[[RetiredElements], None]:
    """Return the render loop's callback: drain ``pending`` on a retirement."""

    def drain(retired: RetiredElements) -> None:
        pending.drain_elements([], retired)

    return drain


class TestSceneReplacementDrainsOnlyItsOwnHub:
    """Two Hubs share scene id ``main`` and element id ``files``.

    The drain the render loop runs on a scene replacement goes through
    ``StaleIds`` and ``PendingInteractions``, so the test drives that path whole.
    """

    @staticmethod
    def _toggle(hub: HubId) -> RemoteEventHandlerInvocation:
        return RemoteEventHandlerInvocation(
            element_id="files",
            action="toggled",
            event_kind="node_toggled",
            scene_id="main",
            hub_token=hub.wire_token,
        )

    def _show_in_both_then_replace_in_a(
        self,
    ) -> tuple[PendingInteractions, Evictions]:
        pending = PendingInteractions(max_age=3.0, max_count=128)
        evicted: list[Evictions] = []

        def on_replaced(retired: RetiredElements) -> None:
            _, lost = pending.drain_elements([], retired)
            evicted.append(lost)

        mgr = SceneReplica(popups=PopupLedger(), on_scene_replaced=on_replaced)
        tree: list[object] = [ButtonElement(id="files", label="files")]
        for hub, fd in ((_HUB_A, 10), (_HUB_B, 20)):
            mgr.handle_framed_scene(_make_scene("main", elements=tree), fd, hub)
        pending.admit([self._toggle(_HUB_A), self._toggle(_HUB_B)], now=100.0)

        replacement = _make_scene("main", elements=[TextElement(id="t", content="x")])
        mgr.handle_framed_scene(replacement, 10, _HUB_A)
        return pending, evicted[-1] if evicted else Evictions.of((), ())

    def test_the_hub_that_lost_the_element_loses_its_toggle(self) -> None:
        pending, evicted = self._show_in_both_then_replace_in_a()

        assert [e.hub_token for e in evicted.lost] == [_HUB_A.wire_token]
        assert [e.hub_token for e in pending.pending_events()] == [_HUB_B.wire_token]

    def test_the_other_hub_keeps_its_toggle(self) -> None:
        pending, _ = self._show_in_both_then_replace_in_a()

        assert _HUB_B.wire_token in {e.hub_token for e in pending.pending_events()}

    def test_a_click_with_no_hub_survives_while_another_hub_holds_its_element(
        self,
    ) -> None:
        """A plain click names no Hub; Hub B still shows ``files``, so it stays."""
        pending = PendingInteractions(max_age=3.0, max_count=128)

        def on_replaced(retired: RetiredElements) -> None:
            pending.drain_elements([], retired)

        mgr = SceneReplica(popups=PopupLedger(), on_scene_replaced=on_replaced)
        tree: list[object] = [ButtonElement(id="files", label="files")]
        for hub, fd in ((_HUB_A, 10), (_HUB_B, 20)):
            mgr.handle_framed_scene(_make_scene("main", elements=tree), fd, hub)
        click = RemoteEventHandlerInvocation(
            element_id="files", action="click", scene_id="main"
        )
        pending.admit([click], now=100.0)

        replacement = _make_scene("main", elements=[TextElement(id="t", content="x")])
        mgr.handle_framed_scene(replacement, 10, _HUB_A)

        assert pending.pending_events() == [click]

    def test_a_click_with_no_hub_is_lost_when_no_hub_holds_its_element(self) -> None:
        pending = PendingInteractions(max_age=3.0, max_count=128)

        def on_replaced(retired: RetiredElements) -> None:
            pending.drain_elements([], retired)

        mgr = SceneReplica(popups=PopupLedger(), on_scene_replaced=on_replaced)
        tree: list[object] = [ButtonElement(id="files", label="files")]
        mgr.handle_framed_scene(_make_scene("main", elements=tree), 10, _HUB_A)
        click = RemoteEventHandlerInvocation(
            element_id="files", action="click", scene_id="main"
        )
        pending.admit([click], now=100.0)

        replacement = _make_scene("main", elements=[TextElement(id="t", content="x")])
        mgr.handle_framed_scene(replacement, 10, _HUB_A)

        assert pending.pending_events() == []


class TestDrainLogsItsCause:
    """The drain's log names why elements were retired, not always a replacement."""

    @staticmethod
    def _show_with_a_queued_click() -> tuple[SceneReplica, PendingInteractions]:
        pending = PendingInteractions(max_age=3.0, max_count=128)
        mgr = SceneReplica(
            popups=PopupLedger(),
            on_scene_replaced=_drains_into(pending),
        )
        tree: list[object] = [ButtonElement(id="b", label="b")]
        mgr.handle_framed_scene(_make_scene("main", elements=tree), 10, _HUB_A)
        pending.admit(
            [RemoteEventHandlerInvocation(element_id="b", action="c", scene_id="main")],
            now=100.0,
        )
        return mgr, pending

    def test_a_replacement_is_logged_as_replaced(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        mgr, _ = self._show_with_a_queued_click()
        gone = _make_scene("main", elements=[TextElement(id="t", content="x")])
        with caplog.at_level(logging.WARNING):
            mgr.handle_framed_scene(gone, 10, _HUB_A)
        assert "cause=replaced" in caplog.text

    def test_a_dismissal_is_logged_as_dismissed(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        mgr, _ = self._show_with_a_queued_click()
        frame = next(iter(mgr.frames.values()))
        with caplog.at_level(logging.WARNING):
            mgr.dismiss_framed_scene(frame, "main")
        assert "cause=dismissed" in caplog.text

    def test_a_closed_frame_is_logged_as_frame_closed(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        mgr, _ = self._show_with_a_queued_click()
        frame = next(iter(mgr.frames.values()))
        with caplog.at_level(logging.WARNING):
            mgr.dispose_frame(frame.frame_id, _HUB_A)
        assert "cause=frame_closed" in caplog.text


@pytest.mark.parametrize(
    "kind",
    [
        "button_clicked",
        "value_changed",
        "header_toggled",
        "tab_changed",
        "row_selection_changed",
    ],
)
def test_a_plain_event_of_every_kind_survives_while_another_hub_holds_its_element(
    kind: str,
) -> None:
    pending = PendingInteractions(max_age=3.0, max_count=128)
    mgr = SceneReplica(
        popups=PopupLedger(),
        on_scene_replaced=_drains_into(pending),
    )
    tree: list[object] = [ButtonElement(id="files", label="files")]
    for hub, fd in ((_HUB_A, 10), (_HUB_B, 20)):
        mgr.handle_framed_scene(_make_scene("main", elements=tree), fd, hub)
    event = RemoteEventHandlerInvocation(
        element_id="files", action="a", event_kind=kind, scene_id="main"
    )
    pending.admit([event], now=100.0)

    mgr.handle_framed_scene(
        _make_scene("main", elements=[TextElement(id="t", content="x")]), 10, _HUB_A
    )

    assert pending.pending_events() == [event]
