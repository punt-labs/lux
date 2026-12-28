"""PurgeSweep — each orphan a manifest names leaves the frame still holding it."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

import pytest

from punt_lux.display.replica.frame import Frame
from punt_lux.display.replica.frame_book import FrameBook
from punt_lux.display.replica.owner_facts_cache import OwnerFactsStore
from punt_lux.display.replica.scene_departure import SceneDeparture
from punt_lux.wire.model import SceneMessage, TextElement
from punt_lux.wire.model.elements.terminal import TerminalElement
from punt_lux.wire.model.identity import HubId, HubScopedKey

if TYPE_CHECKING:
    from punt_lux.display.replica.retired_elements import RetiredCause

_HUB = HubId.stub()
_OTHER = HubId("other.invalid", 2)


@final
class _Disposer:
    """Records the dismissals a departure makes; every frame stays occupied."""

    dismissed: list[tuple[str, str]]
    causes: list[RetiredCause]
    __slots__ = ("causes", "dismissed")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.dismissed = []
        self.causes = []
        return self

    def dismiss_framed_scene(
        self, frame: Frame, scene_id: str, cause: RetiredCause = "dismissed"
    ) -> bool:
        self.causes.append(cause)
        self.dismissed.append((frame.frame_id, scene_id))
        return False

    def dispose_frame(self, frame_id: str, hub: HubId) -> list[str]:
        return []


def _departure() -> tuple[SceneDeparture, FrameBook, _Disposer]:
    book, disposer = FrameBook(), _Disposer()
    return SceneDeparture(book, OwnerFactsStore(), disposer), book, disposer


def _hold(book: FrameBook, scene_id: str, frame_id: str, hub: HubId = _HUB) -> None:
    msg = SceneMessage(
        id=scene_id,
        elements=[TextElement(id=f"t-{scene_id}", content="x")],
        frame_id=frame_id,
    )
    book.ensure(msg, 1, hub)
    book.set_frame(HubScopedKey(hub, scene_id), frame_id)


def test_a_scene_the_manifest_omits_is_dismissed_from_its_frame() -> None:
    departure, book, disposer = _departure()
    _hold(book, "s1", "f")

    departure.sweep.run(_HUB, frozenset(), frozenset({_HUB}))

    assert disposer.dismissed == [("f", "s1")]


def test_a_scene_the_manifest_names_is_left_alone() -> None:
    departure, book, disposer = _departure()
    _hold(book, "s1", "f")

    departure.sweep.run(_HUB, frozenset({"s1"}), frozenset({_HUB}))

    assert disposer.dismissed == []


def test_a_dead_hubs_scene_is_swept() -> None:
    departure, book, disposer = _departure()
    _hold(book, "s1", "f", _OTHER)

    departure.sweep.run(_HUB, frozenset(), frozenset({_HUB}))

    assert disposer.dismissed == [("f", "s1")]


def test_a_swept_scene_is_purged_so_its_frame_keeps_its_place() -> None:
    departure, book, disposer = _departure()
    _hold(book, "s1", "f")

    departure.sweep.run(_HUB, frozenset(), frozenset({_HUB}))

    assert disposer.causes == ["purged"]


def _hold_terminal(book: FrameBook, hub: HubId = _HUB) -> Frame:
    msg = SceneMessage(
        id="terminal-s",
        elements=[TerminalElement(id="t", session="s")],
        frame_id="terminal-s",
    )
    frame = book.ensure(msg, 1, hub)
    frame.scenes[msg.id] = msg
    frame.scene_order.append(msg.id)
    book.set_frame(HubScopedKey(hub, msg.id), msg.frame_id)
    return frame


def test_a_dead_hubs_terminal_is_kept_as_unavailable() -> None:
    departure, book, disposer = _departure()
    _hold_terminal(book)

    departure.sweep.run(_OTHER, frozenset(), frozenset({_OTHER}))

    assert disposer.dismissed == []
    assert departure.lost.holds(_HUB, "terminal-s")


def test_a_live_hub_omitting_its_terminal_removes_it() -> None:
    departure, book, disposer = _departure()
    _hold_terminal(book)

    departure.sweep.run(_HUB, frozenset(), frozenset({_HUB}))

    assert disposer.dismissed == [("terminal-s", "terminal-s")]


_NEXT = HubId(_HUB.hostname, _HUB.pid + 1)


@pytest.mark.parametrize(
    ("restarted", "instance_id", "dropped"),
    [
        (_NEXT, "an-id", [("terminal-s", "terminal-s")]),
        (_NEXT, "another-id", []),
        (_NEXT, "", []),
        (HubId("elsewhere.invalid", _HUB.pid), "an-id", []),
        (_HUB, "an-id", []),
    ],
    ids=["restart", "another-hub-on-the-host", "no-match", "another-host", "same"],
)
def test_only_a_hubs_own_restart_supersedes_its_terminal(
    restarted: HubId, instance_id: str, dropped: list[tuple[str, str]]
) -> None:
    departure, book, disposer = _departure()
    _hold_terminal(book)
    departure.sweep.instances.note(_HUB, "an-id")
    departure.sweep.instances.note(restarted, instance_id)

    departure.sweep.supersede("terminal-s", restarted)

    assert disposer.dismissed == dropped


def test_supersede_leaves_a_frame_with_no_terminal() -> None:
    departure, book, disposer = _departure()
    _hold(book, "s1", "f")

    departure.sweep.instances.note(_HUB, "an-id")
    departure.sweep.instances.note(_NEXT, "an-id")

    departure.sweep.supersede("f", _NEXT)

    assert disposer.dismissed == []


def test_closing_an_unavailable_frame_drops_it_without_asking_a_hub() -> None:
    departure, book, disposer = _departure()
    frame = _hold_terminal(book)
    departure.lost.lose(_HUB, "terminal-s")
    asked: list[object] = []

    departure.of_close(frame, asked.append)

    assert asked == []
    assert disposer.dismissed == [("terminal-s", "terminal-s")]
