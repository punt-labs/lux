"""TileLayout: a frame's place outlives the frame, and a restart of the Display."""

from __future__ import annotations

import itertools
from typing import TYPE_CHECKING

import pytest

from punt_lux.display.tiling.gaps import Gaps
from punt_lux.display.tiling.layout_snapshot import LayoutSnapshot
from punt_lux.display.tiling.place_key import PlaceKey
from punt_lux.display.tiling.tile_action import (
    MoveToRoom,
    SwitchRoom,
    TileAction,
)
from punt_lux.display.tiling.tile_layout import TileLayout
from punt_lux.wire.model.geometry import Rect
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

if TYPE_CHECKING:
    from collections.abc import Callable

HUB = HubId.stub()
RESTARTED_HUB = HubId(HUB.hostname, HUB.pid + 1)
REGION = Rect(0, 0, 1000, 600)


def key(name: str, hub: HubId = HUB) -> HubScopedKey:
    return HubScopedKey(hub, name)


A, B, C, D = (key(n) for n in "abcd")


class FakePort:
    """Frames behind the layout, recording what is put in the dock."""

    def __init__(self) -> None:
        self.docked: list[HubScopedKey] = []

    def accepts_keys(self, frame: HubScopedKey) -> bool:
        return True

    def can_end(self, frame: HubScopedKey) -> bool:
        return False

    def terminal_of(self, frame: HubScopedKey) -> None:
        """No fake frame is a terminal."""

    def rename(self, terminal: HubScopedKey, label: str, answer: object) -> None:
        """Nothing is renamed here."""

    def retitle(self, frame: HubScopedKey, title: str) -> None:
        """No fake frame is retitled."""

    def end(self, frame: HubScopedKey) -> None:
        raise AssertionError(frame)

    def dock(self, frame: HubScopedKey) -> None:
        self.docked.append(frame)

    def origin_hosts(self, frame: HubScopedKey) -> tuple[HubScopedKey, ...]:
        return ()

    def holds_terminal(self, frame: HubScopedKey) -> bool:
        """These tests' frames are terminals: each takes the keys as it arrives."""
        return True

    def floats_by_default(self, frame: HubScopedKey) -> bool:
        return False


def layout_of(*frames: HubScopedKey, port: FakePort | None = None) -> TileLayout:
    layout = TileLayout(port or FakePort(), Gaps.none())
    shown: list[HubScopedKey] = []
    for frame in frames:
        shown.append(frame)
        layout.sync(shown, REGION)
    return layout


def restarted(layout: TileLayout, port: FakePort | None = None) -> TileLayout:
    """Return a fresh layout that read what ``layout`` saved."""
    fresh = TileLayout(port or FakePort(), Gaps.none())
    fresh.restore(LayoutSnapshot.from_dict(layout.snapshot().to_dict()))
    return fresh


def three_tiles() -> TileLayout:
    layout = layout_of(A, B, C)
    layout.select(A)
    layout.apply(TileAction.TOGGLE_SPLIT)
    return layout


def test_tiles_return_to_their_places_in_any_order() -> None:
    before = three_tiles()
    for order in itertools.permutations((A, B, C)):
        after = restarted(before)
        for count in range(1, 4):
            after.sync(list(order[:count]), REGION)
        assert after.rects == before.rects, order


def test_an_absent_frame_takes_no_space() -> None:
    after = restarted(layout_of(A, B))
    after.sync([B], REGION)
    assert after.rects == {B: REGION}


def test_a_lost_frame_keeps_its_place() -> None:
    layout = three_tiles()
    rects = layout.rects
    layout.sync([A, C], REGION)
    layout.sync([A, C, B], REGION)
    assert layout.rects == rects


def test_a_minimized_panel_keeps_its_room_through_restart() -> None:
    layout = layout_of(A)
    blue = layout.rooms.current.id
    layout.sync([], REGION, docked=[A])
    layout.apply(SwitchRoom(2))
    assert layout.snapshot().places[0].room == blue
    after = restarted(layout)
    after.sync([A], REGION)
    assert after.snapshot().places[0].room == blue
    assert after.snapshot().places[0].kind == "docked"
    after.sync([A], REGION)
    assert after.rooms.holding(A).id != blue


def test_a_closed_frame_is_forgotten() -> None:
    layout = three_tiles()
    layout.sync([A, C], REGION, closed={B})
    layout.select(C)
    layout.sync([A, C, B], REGION)
    # B's old place was above C; arriving as new it splits the selected C.
    assert layout.rects[B] == Rect(500, 300, 500, 300)


def test_a_hub_restart_keeps_places() -> None:
    layout = three_tiles()
    rects = {k.local: v for k, v in layout.rects.items()}
    layout.sync([], REGION)
    layout.sync([key(n, RESTARTED_HUB) for n in "cab"], REGION)
    assert {k.local: v for k, v in layout.rects.items()} == rects


def test_a_hub_restart_returns_a_frame_to_its_own_room() -> None:
    layout = layout_of(A, B)
    layout.apply(MoveToRoom(2))  # B, the selected one; Room 1 stays on screen
    layout.sync([], REGION)

    again = [key(n, RESTARTED_HUB) for n in "ab"]
    layout.sync(again, REGION)

    assert [layout.rooms.holding(frame).number for frame in again] == [1, 2]


def test_a_restored_frame_takes_no_selection_from_the_saved_one() -> None:
    layout = layout_of(A, B)
    layout.select(A)
    after = restarted(layout)
    after.sync([A], REGION)
    after.sync([A, B], REGION)
    assert after.selected == A
    assert after.input_owner == A


def test_the_saved_selection_is_taken_back_when_it_arrives_late() -> None:
    layout = layout_of(A, B)
    layout.select(A)
    after = restarted(layout)
    after.sync([B], REGION)
    after.sync([B, A], REGION)
    assert after.selected == A


def test_a_choice_made_meanwhile_stands() -> None:
    layout = layout_of(A, B, C)
    layout.select(A)
    after = restarted(layout)
    after.sync([B, C], REGION)
    after.select(B)
    after.sync([B, C, A], REGION)
    assert after.selected == B


def test_rooms_and_the_room_on_screen_survive() -> None:
    layout = layout_of(A, B)
    layout.apply(MoveToRoom(7))
    layout.apply(SwitchRoom(7))
    after = restarted(layout)
    after.sync([A, B], REGION)
    assert after.rooms.current.number == 7
    assert after.holds(B)
    assert not after.holds(A)


def test_a_floating_frame_returns_floating_to_its_room() -> None:
    layout = layout_of(A, B)
    layout.apply(TileAction.TOGGLE_FLOAT)
    layout.apply(MoveToRoom(2))
    after = restarted(layout)
    after.sync([A, B], REGION)
    after.apply(SwitchRoom(2))
    assert after.has_floating
    assert after.rects == {}


def test_docked_frames_return_to_the_dock_in_their_order() -> None:
    layout = layout_of(A, B, C)
    layout.sync([C], REGION, docked=[B, A])
    port = FakePort()
    after = restarted(layout, port)
    after.sync([A, B, C], REGION)
    after.sync([C], REGION, docked=[A, B])
    assert port.docked == [A, B]
    assert sorted((A, B), key=after.dock_rank) == [B, A]
    assert after.rects == {C: REGION}


def test_a_room_holding_only_absent_places_is_hidden() -> None:
    layout = layout_of(A)
    layout.apply(MoveToRoom(6))
    after = restarted(layout)
    after.sync([], REGION)
    assert [e.number for e in after.rooms.entries()] == [1, 2, 3, 4]
    after.sync([A], REGION)
    assert [e.number for e in after.rooms.entries()] == [1, 2, 3, 4, 6]


def test_at_most_64_absent_places_are_kept_and_the_oldest_goes_first() -> None:
    layout = TileLayout(FakePort(), Gaps.none())
    frames = [key(f"f{n}") for n in range(70)]
    for frame in frames:
        layout.sync([frame], REGION)
    layout.sync([], REGION)
    kept = [p.place.frame for p in layout.snapshot().places]
    assert kept == [f"f{n}" for n in range(6, 70)]


def _away_from_its_selection() -> TileLayout:
    """Restart with A selected, and bring back only B and C."""
    before = layout_of(A, B, C)
    before.select(A)
    after = restarted(before)
    after.sync([B, C], REGION)
    return after


def _point_at(layout: TileLayout, *frames: HubScopedKey) -> None:
    for frame in frames:
        layout.pointer_over(frame, moved=True, button_held=False, popup_open=False)


def _switch_away_and_back(layout: TileLayout) -> None:
    layout.apply(SwitchRoom(2))
    layout.apply(SwitchRoom(1))


def _point_at_c(layout: TileLayout) -> None:
    _point_at(layout, B, C)


def _point_at_selected(layout: TileLayout) -> None:
    assert layout.selected is not None
    _point_at(layout, layout.selected)


def _toggle_full_screen(layout: TileLayout) -> None:
    layout.apply(TileAction.TOGGLE_FULLSCREEN)


@pytest.mark.parametrize(
    "act",
    [
        _point_at_c,
        _point_at_selected,
        _toggle_full_screen,
        _switch_away_and_back,
        TileLayout.typed,
    ],
    ids=[
        "pointer",
        "pointer on the selection",
        "layout action",
        "room switch",
        "typing",
    ],
)
def test_a_returning_frame_leaves_what_the_user_has_since_chosen(
    act: Callable[[TileLayout], object],
) -> None:
    layout = _away_from_its_selection()
    act(layout)
    chosen, full = layout.input_owner, layout.is_full_screen

    layout.sync([B, C, A], REGION)

    assert (layout.input_owner, layout.is_full_screen) == (chosen, full)


def test_a_choice_the_user_has_replaced_is_not_saved() -> None:
    layout = _away_from_its_selection()
    layout.apply(TileAction.TOGGLE_FULLSCREEN)
    chosen = layout.selected
    assert chosen is not None

    (room, *_) = layout.snapshot().rooms

    assert room.selected == (PlaceKey.of(chosen),)


def test_docked_frames_keep_their_order_past_closes_to_the_left() -> None:
    a, b, c, d, e, f = (key(n) for n in "abcdef")
    layout = layout_of(a, b, c, d, e, f)
    layout.sync([e, f], REGION, docked=[a, b, c, d])
    layout.sync([e, f], REGION, docked=[a, b, d])
    layout.sync([e, f], REGION, docked=[d], closed=[a, b])
    layout.sync([f], REGION, docked=[d, e])

    after = restarted(layout)
    after.sync([c, d, e, f], REGION)

    assert sorted((e, d, c), key=after.dock_rank) == [c, d, e]


def test_toggle_split_with_a_frame_away_keeps_its_place() -> None:
    layout = layout_of(A, B, C)
    layout.sync([A, B], REGION)
    layout.select(B)
    layout.apply(TileAction.TOGGLE_SPLIT)
    layout.sync([A, B], REGION)
    assert layout.rects == {A: Rect(0, 0, 1000, 300), B: Rect(0, 300, 1000, 300)}

    layout.sync([A, B, C], REGION)

    assert layout.rects == {
        A: Rect(0, 0, 1000, 300),
        B: Rect(0, 300, 1000, 150),
        C: Rect(0, 450, 1000, 150),
    }
