"""Frames not yet looked at: who gets a dot, and what takes it away."""

from __future__ import annotations

from punt_lux.display.tiling.gaps import Gaps
from punt_lux.display.tiling.tile_action import MoveToRoom, SwitchRoom
from punt_lux.display.tiling.tile_layout import TileLayout
from punt_lux.wire.model.geometry import Rect
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

HUB = HubId.stub()
REGION = Rect(0, 0, 1000, 600)
A, B, C = (HubScopedKey(HUB, n) for n in "abc")


class _Port:
    def accepts_keys(self, frame: HubScopedKey) -> bool:
        return True

    def can_end(self, frame: HubScopedKey) -> bool:
        return False

    def holds_terminal(self, frame: HubScopedKey) -> bool:
        """These tests' frames are terminals: each takes the keys as it arrives."""
        return True

    def floats_by_default(self, frame: HubScopedKey) -> bool:
        return False

    def initial_room(self, frame: HubScopedKey) -> None:
        return None

    def origin_hosts(self, frame: HubScopedKey) -> tuple[HubScopedKey, ...]:
        return ()

    def terminal_of(self, frame: HubScopedKey) -> None:
        """No frame here is a terminal."""

    def rename(self, terminal: HubScopedKey, label: str, answer: object) -> None:
        """Nothing is renamed here."""

    def retitle(self, frame: HubScopedKey, title: str) -> None:
        """Nothing is retitled here."""

    def end(self, frame: HubScopedKey) -> None:
        raise AssertionError(frame)

    def dock(self, frame: HubScopedKey) -> None:
        """The test says what is docked."""


def _layout() -> TileLayout:
    """Lay out two frames; the second is selected."""
    layout = TileLayout(_Port(), Gaps.none())
    layout.sync([A, B], REGION)
    return layout


def _marked(layout: TileLayout) -> list[int]:
    return [e.number for e in layout.rooms.entries() if e.is_marked]


def test_an_ask_marks_a_frame_beside_the_selected_one() -> None:
    layout = _layout()
    layout.ask_for_a_look(A)

    assert A in layout.unlooked
    assert layout.selected == B
    assert _marked(layout) == []  # the name carries it in the Room on screen


def test_the_frame_with_the_persons_input_gets_none() -> None:
    layout = _layout()
    layout.ask_for_a_look(B)

    assert B not in layout.unlooked


def test_an_ask_never_moves_or_focuses() -> None:
    layout = _layout()
    layout.take_focus_request()
    before = dict(layout.rects)
    layout.ask_for_a_look(A)

    assert layout.selected == B
    assert layout.take_focus_request() is None
    assert layout.rects == before


def test_another_rooms_number_carries_the_dot_until_visited() -> None:
    layout = _layout()
    layout.apply(MoveToRoom(2))  # B goes; A is selected here
    layout.ask_for_a_look(B)
    assert _marked(layout) == [2]

    layout.apply(SwitchRoom(2))

    assert B not in layout.unlooked


def test_clicking_the_frame_takes_the_dot_away() -> None:
    layout = _layout()
    layout.ask_for_a_look(A)

    layout.select(A)

    assert A not in layout.unlooked


def test_the_pointer_passing_over_leaves_the_dot() -> None:
    layout = _layout()
    layout.ask_for_a_look(A)

    layout.pointer_over(A, moved=True, button_held=False, popup_open=False)

    assert A in layout.unlooked


def test_typing_in_the_frame_takes_the_dot_away() -> None:
    layout = _layout()
    layout.ask_for_a_look(A)
    layout.pointer_over(A, moved=True, button_held=False, popup_open=False)

    layout.typed()

    assert A not in layout.unlooked


def test_a_docked_frame_keeps_the_dot_until_undocked() -> None:
    layout = _layout()
    layout.sync([B], REGION, docked=[A])
    layout.ask_for_a_look(A)
    layout.sync([B], REGION, docked=[A])
    assert A in layout.unlooked

    layout.sync([A, B], REGION)

    assert A not in layout.unlooked


def test_docking_a_marked_frame_keeps_its_dot() -> None:
    layout = _layout()
    layout.ask_for_a_look(A)

    layout.sync([B], REGION, docked=[A])

    assert A in layout.unlooked


def test_a_closed_frame_loses_its_dot() -> None:
    layout = _layout()
    layout.ask_for_a_look(A)

    layout.sync([B], REGION, closed=[A])
    layout.ask_for_a_look(A)

    assert A not in layout.unlooked
