"""DisplayStateProxy -- the Display's widget/frame state, scoped and normalized."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Self, final

import pytest

from punt_lux.display.renderers.imgui.continuous_edit_selection import (
    ContinuousEditArbiter,
)
from punt_lux.display.renderers.rgba_buffer import RgbaBuffer
from punt_lux.display.replica.table_states import TableStates
from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.operations.display_reply import DisplayFault, DisplayReplied, DisplayReply
from punt_lux.operations.display_state_proxy import DisplayStateProxy, _RawDisplayState
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.operations.common import OpError

_C1 = ConnectionId("c1")
_C2 = ConnectionId("c2")
_SCOPE_1 = Scope.in_process(_C1)
_SCOPE_2 = Scope.in_process(_C2)


@final
class _StubPort:
    """A DisplayPort that returns one preset reply to every query."""

    _reply: DisplayReply
    __slots__ = ("_reply",)

    def __new__(cls, reply: DisplayReply) -> Self:
        self = super().__new__(cls)
        self._reply = reply
        return self

    def query(self, method: str, params: Mapping[str, object]) -> DisplayReply:
        del method, params
        return self._reply

    def ping(self, wait: float | None) -> DisplayReply:
        del wait
        return self._reply

    @property
    def is_connected(self) -> bool:
        return True


def test_snapshot_reads_the_callers_own_scene_and_frame() -> None:
    composed = ConnectionScopedId.compose(_C1, "s1")
    frame = ConnectionScopedId.compose(_C1, "f1")
    payload = {
        "scenes": {composed: {"count": 3.0, "label": "hi"}},
        "frames": [
            {
                "frame_id": frame,
                "visibility": "on_screen",
                "active_tab": composed,
                "cascade_index": 0,
                "room": 1,
            }
        ],
    }
    proxy = DisplayStateProxy(_StubPort(DisplayReplied(payload=payload)))

    result = proxy.snapshot(_SCOPE_1)

    assert not isinstance(result, OpError)
    assert result.scenes["s1"].values == {"count": 3.0, "label": "hi"}
    assert result.frames[0].frame_id == "f1"
    assert result.frames[0].active_tab == "s1"


def test_snapshot_normalizes_a_composed_scene_id_to_the_callers_local_id() -> None:
    composed = ConnectionScopedId.compose(_C1, "my-scene")
    frame = ConnectionScopedId.compose(_C1, "f1")
    payload = {
        "scenes": {composed: {}},
        "frames": [
            {
                "frame_id": frame,
                "visibility": "docked",
                "active_tab": composed,
                "cascade_index": 0,
                "room": 1,
            }
        ],
    }
    proxy = DisplayStateProxy(_StubPort(DisplayReplied(payload=payload)))

    result = proxy.snapshot(_SCOPE_1)

    assert not isinstance(result, OpError)
    assert list(result.scenes) == ["my-scene"]
    assert result.frames[0].active_tab == "my-scene"


def test_snapshot_excludes_a_scene_owned_by_another_connection() -> None:
    # The security boundary: another connection's widget values (a typed
    # password, a chosen color) must never reach a caller who does not own
    # the scene, even though the display's one flat reply holds it too.
    mine = ConnectionScopedId.compose(_C1, "mine")
    theirs = ConnectionScopedId.compose(_C2, "theirs")
    payload = {
        "scenes": {
            mine: {"a": 1.0},
            theirs: {"secret": "typed-password"},
        },
        "frames": [],
    }
    proxy = DisplayStateProxy(_StubPort(DisplayReplied(payload=payload)))

    result = proxy.snapshot(_SCOPE_1)

    assert not isinstance(result, OpError)
    assert list(result.scenes) == ["mine"]


def test_snapshot_never_drops_a_scene_when_two_connections_share_a_local_name() -> None:
    # This is the collision the unscoped version of this proxy used to have:
    # two connections independently choosing the identical local scene name
    # ("chart") used to land in one unscoped dict and overwrite each other.
    # Scoping by connection closes it structurally -- each caller still sees
    # its own "chart" untouched, whichever order the wire payload lists them.
    mine = ConnectionScopedId.compose(_C1, "chart")
    theirs = ConnectionScopedId.compose(_C2, "chart")
    payload = {
        "scenes": {mine: {"who": "c1"}, theirs: {"who": "c2"}},
        "frames": [],
    }
    proxy = DisplayStateProxy(_StubPort(DisplayReplied(payload=payload)))

    as_c1 = proxy.snapshot(_SCOPE_1)
    as_c2 = proxy.snapshot(_SCOPE_2)

    assert not isinstance(as_c1, OpError)
    assert not isinstance(as_c2, OpError)
    assert as_c1.scenes["chart"].values == {"who": "c1"}
    assert as_c2.scenes["chart"].values == {"who": "c2"}


def test_snapshot_normalizes_the_callers_own_frame_id_to_its_local_name() -> None:
    # Each scene uses a frame ID qualified by the owning
    # connection (DES-086), so the display's real reply carries the composed
    # form -- not the bare "f1" the other tests in this file use as a
    # simplified stand-in. A caller comparing its own local frame name
    # ("vox.music") against this reply must see that same local name back,
    # or it wrongly concludes the frame does not exist while the display
    # is raising it just fine under the composed id it consistently uses.
    composed = ConnectionScopedId.compose(_C1, "vox.music")
    payload = {
        "scenes": {},
        "frames": [
            {
                "frame_id": composed,
                "visibility": "on_screen",
                "active_tab": None,
                "cascade_index": 0,
                "room": 1,
            }
        ],
    }
    proxy = DisplayStateProxy(_StubPort(DisplayReplied(payload=payload)))

    result = proxy.snapshot(_SCOPE_1)

    assert not isinstance(result, OpError)
    assert result.frames[0].frame_id == "vox.music"


def test_snapshot_omits_a_frame_owned_by_another_connection() -> None:
    # A client inspects only what it put into the Hub (DES-086), and its ids
    # come back local (DES-092): a foreign frame, and so its composed id, is
    # absent from the read.
    theirs = ConnectionScopedId.compose(_C2, "vox.music")
    payload = {
        "scenes": {},
        "frames": [
            {
                "frame_id": theirs,
                "visibility": "on_screen",
                "active_tab": None,
                "cascade_index": 0,
                "room": 1,
            }
        ],
    }
    proxy = DisplayStateProxy(_StubPort(DisplayReplied(payload=payload)))

    result = proxy.snapshot(_SCOPE_1)

    assert not isinstance(result, OpError)
    assert result.frames == []
    assert theirs not in repr(result)


def test_snapshot_hides_an_active_tab_owned_by_another_connection() -> None:
    theirs = ConnectionScopedId.compose(_C2, "theirs")
    mine = ConnectionScopedId.compose(_C1, "f1")
    payload = {
        "scenes": {},
        "frames": [
            {
                "frame_id": mine,
                "visibility": "on_screen",
                "active_tab": theirs,
                "cascade_index": 0,
                "room": 1,
            }
        ],
    }
    proxy = DisplayStateProxy(_StubPort(DisplayReplied(payload=payload)))

    result = proxy.snapshot(_SCOPE_1)

    assert not isinstance(result, OpError)
    # The caller's own frame is still reported; only the foreign scene id it
    # names is hidden.
    assert result.frames[0].frame_id == "f1"
    assert result.frames[0].active_tab is None


def test_snapshot_drops_a_non_composed_store_key_rather_than_attribute_it() -> None:
    # A key installed through a lower-level API directly carries no separator
    # (DES-086 invariant violation, logged elsewhere) -- unattributable to any
    # connection, so it is excluded rather than guessed at.
    payload = {"scenes": {"legacy-key": {"x": 1.0}}, "frames": []}
    proxy = DisplayStateProxy(_StubPort(DisplayReplied(payload=payload)))

    result = proxy.snapshot(_SCOPE_1)

    assert not isinstance(result, OpError)
    assert result.scenes == {}


def test_snapshot_preserves_none_active_tab_as_no_scenes_shown() -> None:
    payload = {
        "scenes": {},
        "frames": [
            {
                "frame_id": ConnectionScopedId.compose(_C1, "f1"),
                "visibility": "docked",
                "active_tab": None,
                "cascade_index": 0,
                "room": 1,
            }
        ],
    }
    proxy = DisplayStateProxy(_StubPort(DisplayReplied(payload=payload)))

    result = proxy.snapshot(_SCOPE_1)

    assert not isinstance(result, OpError)
    assert result.frames[0].active_tab is None


def test_snapshot_passes_through_a_display_fault_as_an_operror() -> None:
    proxy = DisplayStateProxy(_StubPort(DisplayFault.UNAVAILABLE))

    result = proxy.snapshot(_SCOPE_1)

    assert isinstance(result, OpError)
    assert result.code == "display_unavailable"


def test_snapshot_rejects_a_malformed_payload_as_an_operror() -> None:
    proxy = DisplayStateProxy(
        _StubPort(DisplayReplied(payload={"scenes": "not-a-dict"}))
    )

    result = proxy.snapshot(_SCOPE_1)

    assert isinstance(result, OpError)


def test_snapshot_rejects_a_reply_that_omits_the_frames_key() -> None:
    # The display-side handler always emits both keys; an omitted one is a
    # producer/version-skew bug and must fault, not silently decode as empty.
    proxy = DisplayStateProxy(_StubPort(DisplayReplied(payload={"scenes": {}})))

    result = proxy.snapshot(_SCOPE_1)

    assert isinstance(result, OpError)


def test_snapshot_rejects_a_reply_that_omits_the_scenes_key() -> None:
    proxy = DisplayStateProxy(_StubPort(DisplayReplied(payload={"frames": []})))

    result = proxy.snapshot(_SCOPE_1)

    assert isinstance(result, OpError)


def test_snapshot_decodes_the_rgba_tuple_the_display_actually_emits() -> None:
    # End to end: the real Display-side producer (WidgetState.observable_snapshot,
    # not a hand-typed payload) emits a color's RGBA tuple[float, ...] -- this
    # must decode Hub-side without a ValidationError, or the two WireScalar
    # definitions (display/replica/wire_scalar_shape.py and this module's) have
    # drifted apart again.
    state = WidgetState(TableStates())
    state.set("swatch", (0.1, 0.2, 0.3, 1.0))
    composed = ConnectionScopedId.compose(_C1, "s1")
    payload = {"scenes": {composed: state.observable_snapshot()}, "frames": []}
    proxy = DisplayStateProxy(_StubPort(DisplayReplied(payload=payload)))

    result = proxy.snapshot(_SCOPE_1)

    assert not isinstance(result, OpError)
    assert result.scenes["s1"].values == {"swatch": (0.1, 0.2, 0.3, 1.0)}


def _state_with_pending_color_commit() -> WidgetState:
    """Return the state a real color-picker release leaves: a queued commit."""
    state = WidgetState(TableStates())
    arbiter = ContinuousEditArbiter(state, "swatch", RgbaBuffer())
    arbiter.commit((0.5, 0.5, 0.5, 1.0), (0.1, 0.2, 0.3, 1.0))
    return state


def test_snapshot_survives_a_pending_color_commit_in_another_connections_scene() -> (
    None
):
    # The commit queue is internal bookkeeping: a pending colour edit on c1's
    # scene must neither fail c2's query nor surface in the snapshot.
    state = _state_with_pending_color_commit()
    payload = {
        "scenes": {
            ConnectionScopedId.compose(_C1, "s1"): state.observable_snapshot(),
            ConnectionScopedId.compose(_C2, "s2"): {"label": "mine"},
        },
        "frames": [],
    }
    proxy = DisplayStateProxy(_StubPort(DisplayReplied(payload=payload)))

    result = proxy.snapshot(_SCOPE_2)

    assert not isinstance(result, OpError)
    assert result.scenes["s2"].values == {"label": "mine"}


def test_another_connections_malformed_scene_does_not_fail_my_query() -> None:
    other = ConnectionScopedId.compose(_C1, "secret-scene")
    mine = ConnectionScopedId.compose(_C2, "s2")
    payload = {
        "scenes": {other: {"slot": [["bad"]]}, mine: {"label": "mine"}},
        "frames": [],
    }
    proxy = DisplayStateProxy(_StubPort(DisplayReplied(payload=payload)))

    result = proxy.snapshot(_SCOPE_2)

    assert not isinstance(result, OpError)
    assert result.scenes["s2"].values == {"label": "mine"}


def test_my_own_malformed_scene_faults_without_naming_the_scene_or_slot() -> None:
    mine = ConnectionScopedId.compose(_C2, "secret-scene")
    payload = {"scenes": {mine: {"slot": [["bad"]]}}, "frames": []}
    proxy = DisplayStateProxy(_StubPort(DisplayReplied(payload=payload)))

    result = proxy.snapshot(_SCOPE_2)

    assert isinstance(result, OpError)
    assert "secret-scene" not in result.reason
    assert "slot" not in result.reason


def test_malformed_reply_log_records_error_type_count_and_depth(
    caplog: pytest.LogCaptureFixture,
) -> None:
    mine = ConnectionScopedId.compose(_C2, "secret-scene")
    payload = {"scenes": {mine: {"secret-slot": [["bad"]]}}, "frames": []}
    proxy = DisplayStateProxy(_StubPort(DisplayReplied(payload=payload)))

    with caplog.at_level(logging.WARNING):
        proxy.snapshot(_SCOPE_2)

    message = caplog.records[-1].getMessage()
    assert "first error string_type" in message
    assert "5 errors" in message
    assert "loc depth 5" in message
    assert "secret-scene" not in message
    assert "secret-slot" not in message


def _frame(frame_id: str, visibility: str = "on_screen") -> dict[str, object]:
    return {
        "frame_id": frame_id,
        "visibility": visibility,
        "active_tab": None,
        "cascade_index": 0,
        "room": 1,
    }


def test_another_connections_malformed_frame_does_not_fail_my_query() -> None:
    theirs = ConnectionScopedId.compose(_C1, "f1")
    mine = ConnectionScopedId.compose(_C2, "f2")
    payload = {
        "scenes": {},
        "frames": [_frame(theirs, "not-a-visibility"), _frame(mine)],
    }
    proxy = DisplayStateProxy(_StubPort(DisplayReplied(payload=payload)))

    result = proxy.snapshot(_SCOPE_2)

    assert not isinstance(result, OpError)
    assert [frame.frame_id for frame in result.frames] == ["f2"]


def test_another_connections_valid_frame_is_not_reported() -> None:
    theirs = ConnectionScopedId.compose(_C1, "f1")
    payload = {"scenes": {}, "frames": [_frame(theirs)]}
    proxy = DisplayStateProxy(_StubPort(DisplayReplied(payload=payload)))

    result = proxy.snapshot(_SCOPE_2)

    assert not isinstance(result, OpError)
    assert result.frames == []


def test_my_own_malformed_frame_faults_naming_only_the_frames_section() -> None:
    mine = ConnectionScopedId.compose(_C2, "secret-frame")
    payload = {"scenes": {}, "frames": [_frame(mine, "not-a-visibility")]}
    proxy = DisplayStateProxy(_StubPort(DisplayReplied(payload=payload)))

    result = proxy.snapshot(_SCOPE_2)

    assert isinstance(result, OpError)
    assert result.reason.endswith("frames")
    assert "no identifiable owner" not in result.reason
    assert "secret-frame" not in result.reason


def test_another_connections_malformed_frame_is_dropped_silently(
    caplog: pytest.LogCaptureFixture,
) -> None:
    theirs = ConnectionScopedId.compose(_C1, "secret-frame")
    payload = {"scenes": {}, "frames": [_frame(theirs, "not-a-visibility")]}
    proxy = DisplayStateProxy(_StubPort(DisplayReplied(payload=payload)))

    with caplog.at_level(logging.WARNING):
        result = proxy.snapshot(_SCOPE_2)

    assert not isinstance(result, OpError)
    assert caplog.records == []


def test_a_non_composed_store_key_is_logged_once_per_query_without_the_key(
    caplog: pytest.LogCaptureFixture,
) -> None:
    mine = ConnectionScopedId.compose(_C2, "s2")
    payload = {
        "scenes": {"secret-a": {}, "secret-b": {}, mine: {"label": "mine"}},
        "frames": [],
    }
    proxy = DisplayStateProxy(_StubPort(DisplayReplied(payload=payload)))

    with caplog.at_level(logging.WARNING):
        proxy.snapshot(_SCOPE_2)
        proxy.snapshot(_SCOPE_2)

    messages = [r.getMessage() for r in caplog.records]
    assert len(messages) == 2
    assert all("secret" not in message for message in messages)


def test_a_composed_connection_id_never_reaches_the_log(
    caplog: pytest.LogCaptureFixture,
) -> None:
    other = ConnectionScopedId.compose(_C1, "s1")
    payload = {"scenes": {other: {"label": "x"}}, "frames": []}
    proxy = DisplayStateProxy(_StubPort(DisplayReplied(payload=payload)))

    with caplog.at_level(logging.WARNING):
        proxy.snapshot(_SCOPE_2)

    assert caplog.records == []


def test_validating_without_the_scope_context_is_a_programmer_error() -> None:
    # pydantic wraps a ValueError into a ValidationError, which the proxy would
    # report as a malformed Display reply; a missing context is the caller's bug.
    with pytest.raises(ProgrammerError, match="validation context"):
        _RawDisplayState.model_validate({"scenes": {}, "frames": []})


def test_frames_with_no_identifiable_owner_are_dropped_and_logged_as_a_count(
    caplog: pytest.LogCaptureFixture,
) -> None:
    mine = ConnectionScopedId.compose(_C2, "f2")
    payload = {
        "scenes": {},
        "frames": [_frame("secret-frame"), {"frame_id": 7}, 5, _frame(mine)],
    }
    proxy = DisplayStateProxy(_StubPort(DisplayReplied(payload=payload)))

    with caplog.at_level(logging.WARNING):
        result = proxy.snapshot(_SCOPE_2)

    assert not isinstance(result, OpError)
    assert [frame.frame_id for frame in result.frames] == ["f2"]
    messages = [r.getMessage() for r in caplog.records]
    assert messages == ["display_state reply held 3 frames with no identifiable owner"]


@pytest.mark.parametrize(
    "ownerless",
    [
        {"visibility": "on_screen", "active_tab": None, "cascade_index": 0, "room": 1},
        {**_frame("x"), "frame_id": None},
        {**_frame("x"), "frame_id": 7},
        {**_frame("not-composed"), "visibility": "bogus"},
        5,
    ],
)
def test_a_frame_with_no_identifiable_owner_cannot_fail_the_read(
    ownerless: object,
) -> None:
    mine = ConnectionScopedId.compose(_C2, "f2")
    payload = {"scenes": {}, "frames": [ownerless, _frame(mine)]}
    proxy = DisplayStateProxy(_StubPort(DisplayReplied(payload=payload)))

    result = proxy.snapshot(_SCOPE_2)

    assert not isinstance(result, OpError)
    assert [frame.frame_id for frame in result.frames] == ["f2"]


def test_a_valid_frame_with_a_non_composed_id_is_not_shown_to_any_caller() -> None:
    payload = {"scenes": {}, "frames": [_frame("stray-secret")]}
    proxy = DisplayStateProxy(_StubPort(DisplayReplied(payload=payload)))

    result = proxy.snapshot(_SCOPE_2)

    assert not isinstance(result, OpError)
    assert result.frames == []


def test_a_tuple_of_frames_is_filtered_like_a_list() -> None:
    mine = ConnectionScopedId.compose(_C2, "f2")
    theirs = ConnectionScopedId.compose(_C1, "f1")
    payload = {"scenes": {}, "frames": (_frame(mine), _frame(theirs, "bogus"))}
    proxy = DisplayStateProxy(_StubPort(DisplayReplied(payload=payload)))

    result = proxy.snapshot(_SCOPE_2)

    assert not isinstance(result, OpError)
    assert [frame.frame_id for frame in result.frames] == ["f2"]


def test_an_ownerless_frame_does_not_hide_the_callers_own_malformed_frame() -> None:
    mine = ConnectionScopedId.compose(_C2, "secret-mine")
    payload = {"scenes": {}, "frames": [_frame(mine, "bogus"), 5]}
    proxy = DisplayStateProxy(_StubPort(DisplayReplied(payload=payload)))

    result = proxy.snapshot(_SCOPE_2)

    assert isinstance(result, OpError)
    assert result.reason == "malformed display_state reply: frames"


def test_an_ownerless_frame_does_not_hide_the_callers_own_malformed_scene() -> None:
    mine = ConnectionScopedId.compose(_C2, "s")
    payload = {"scenes": {mine: 5}, "frames": [5]}
    proxy = DisplayStateProxy(_StubPort(DisplayReplied(payload=payload)))

    result = proxy.snapshot(_SCOPE_2)

    assert isinstance(result, OpError)
    assert result.reason == "malformed display_state reply: scenes"


def test_faults_in_both_of_the_callers_sections_name_both() -> None:
    mine = ConnectionScopedId.compose(_C2, "s")
    payload = {"scenes": {mine: 5}, "frames": [_frame(mine, "bogus")]}
    proxy = DisplayStateProxy(_StubPort(DisplayReplied(payload=payload)))

    result = proxy.snapshot(_SCOPE_2)

    assert isinstance(result, OpError)
    assert result.reason == "malformed display_state reply: scenes and frames"


@pytest.mark.parametrize(
    ("payload", "section"),
    [
        ({"scenes": {}, "frames": None}, "frames"),
        ({"scenes": {}}, "frames"),
        ({"scenes": {}, "frames": "bad"}, "frames"),
        ({"scenes": None, "frames": []}, "scenes"),
        ({"frames": []}, "scenes"),
        ({"scenes": [], "frames": []}, "scenes"),
    ],
)
def test_a_malformed_section_is_the_displays_fault_not_the_callers(
    payload: dict[str, object], section: str
) -> None:
    proxy = DisplayStateProxy(_StubPort(DisplayReplied(payload=payload)))

    result = proxy.snapshot(_SCOPE_2)

    assert isinstance(result, OpError)
    assert result.reason == (
        f"malformed display_state reply: the Display sent a malformed {section}"
    )


def test_a_missing_scope_is_a_programmer_error_even_when_the_reply_is_malformed() -> (
    None
):
    with pytest.raises(ProgrammerError, match="validation context"):
        _RawDisplayState.model_validate({"scenes": "bad", "frames": "bad"})


def test_a_non_string_scene_key_is_dropped_not_an_exception(
    caplog: pytest.LogCaptureFixture,
) -> None:
    mine = ConnectionScopedId.compose(_C2, "s")
    theirs = ConnectionScopedId.compose(_C1, "t")
    payload = {"scenes": {1: {}, theirs: 5, mine: {"a": 1.0}}, "frames": []}
    proxy = DisplayStateProxy(_StubPort(DisplayReplied(payload=payload)))

    with caplog.at_level(logging.WARNING):
        result = proxy.snapshot(_SCOPE_2)

    assert not isinstance(result, OpError)
    assert list(result.scenes) == ["s"]
    assert [r.getMessage() for r in caplog.records] == [
        "display_state reply held 1 scenes with no identifiable owner"
    ]


@pytest.mark.parametrize("tab", ["foreign", "stray-secret"])
def test_an_own_frames_unowned_active_tab_is_hidden_and_logged_as_a_count(
    caplog: pytest.LogCaptureFixture, tab: str
) -> None:
    mine = ConnectionScopedId.compose(_C2, "f2")
    named = ConnectionScopedId.compose(_C1, "theirs") if tab == "foreign" else tab
    payload = {"scenes": {}, "frames": [{**_frame(mine), "active_tab": named}]}
    proxy = DisplayStateProxy(_StubPort(DisplayReplied(payload=payload)))

    with caplog.at_level(logging.WARNING):
        result = proxy.snapshot(_SCOPE_2)

    assert not isinstance(result, OpError)
    assert result.frames[0].active_tab is None
    assert [r.getMessage() for r in caplog.records] == [
        "display_state reply held 1 active tabs the caller does not own"
    ]


def test_a_display_section_fault_and_a_callers_own_fault_are_both_named() -> None:
    mine = ConnectionScopedId.compose(_C2, "s")
    payload = {"scenes": {mine: 5}, "frames": None}
    proxy = DisplayStateProxy(_StubPort(DisplayReplied(payload=payload)))

    result = proxy.snapshot(_SCOPE_2)

    assert isinstance(result, OpError)
    assert result.reason == (
        "malformed display_state reply: the Display sent a malformed frames; scenes"
    )


@pytest.mark.parametrize("frames", [bytearray(b"ab"), bytearray(), b"ab", "ab"])
def test_frames_that_are_neither_a_list_nor_a_tuple_are_the_displays_fault(
    frames: object,
) -> None:
    proxy = DisplayStateProxy(
        _StubPort(DisplayReplied(payload={"scenes": {}, "frames": frames}))
    )

    result = proxy.snapshot(_SCOPE_2)

    assert isinstance(result, OpError)
    assert result.reason.endswith("the Display sent a malformed frames")
