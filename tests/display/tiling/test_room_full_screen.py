"""What ends full screen: a tile coming in, the selected frame leaving."""

from __future__ import annotations

import pytest

from punt_lux.display.tiling.tile_action import MoveToRoom, SwitchRoom, TileAction
from tests.display.tiling.test_rooms import A, B, C, Desk


def room_state(desk: Desk, number: int = 1) -> tuple[bool, set[object]]:
    """Return Room ``number``'s full-screen flag and the frames it has tiled."""
    room = desk.layout.rooms.room(number)
    return (room.area.is_full, set(room.area.rects))


def full_desk(*, floating: bool = False) -> Desk:
    """Return a desk with A and B tiled and B full screen; C may float."""
    desk = Desk(A, B, floating={C} if floating else None)
    desk.apply(TileAction.TOGGLE_FULLSCREEN)
    assert room_state(desk) == (True, {A, B})
    return desk


@pytest.mark.parametrize(("floating", "tiles"), [(False, {A, B, C}), (True, {A, B})])
def test_an_arrival_ends_full_screen(floating: bool, tiles: set[object]) -> None:
    desk = full_desk(floating=floating)

    desk.arrive(C)

    assert room_state(desk) == (False, tiles)


@pytest.mark.parametrize(("gone", "after"), [(B, (False, {A})), (A, (True, {B}))])
def test_only_the_selected_frame_leaving_ends_full_screen(
    gone: object, after: tuple[bool, set[object]]
) -> None:
    desk = full_desk()

    desk.open = [f for f in desk.open if f != gone]
    desk.sync()

    assert room_state(desk) == after


def test_moving_the_frame_away_ends_full_screen_where_it_left() -> None:
    desk = full_desk()

    desk.apply(MoveToRoom(2))

    assert (room_state(desk, 1), room_state(desk, 2)) == (
        (False, {A}),
        (False, {B}),
    )


def test_the_room_moved_into_stays_full_screen() -> None:
    desk = Desk(A, B)
    desk.apply(SwitchRoom(2))
    desk.arrive(C)
    desk.apply(TileAction.TOGGLE_FULLSCREEN)
    desk.apply(SwitchRoom(1))
    assert room_state(desk, 2) == (True, {C})

    desk.apply(MoveToRoom(2))

    assert room_state(desk, 2) == (True, {B, C})


def test_a_frame_returning_to_its_kept_place_leaves_full_screen_on() -> None:
    desk = full_desk()
    desk.open.remove(A)
    desk.sync()
    assert room_state(desk) == (True, {B})

    desk.arrive(A)

    assert room_state(desk) == (True, {A, B})
