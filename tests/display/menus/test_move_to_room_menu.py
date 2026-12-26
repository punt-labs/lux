"""Move to Room: the Rooms offered, and what choosing one asks."""

from __future__ import annotations

import pytest

from punt_lux.display.menus.move_to_room_menu import MoveToRoomMenu
from punt_lux.display.replica.frame import Frame
from punt_lux.display.tiling.tile_action import MoveToRoom
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from tests.menu_doubles import FakeImGui, FakeRooms, make_frame


def _key(frame: Frame) -> HubScopedKey:
    return HubScopedKey(frame.hub, frame.frame_id)


def _drawn(rooms: FakeRooms, *clicks: str) -> FakeImGui:
    imgui = FakeImGui(clicks)
    MoveToRoomMenu(rooms).submenu().render(imgui)
    return imgui


def test_move_to_room_lists_the_offered_rooms_and_checks_the_current_one() -> None:
    frame = make_frame("a")
    imgui = _drawn(FakeRooms(current=2, selected=_key(frame)))

    assert list(imgui.labels_under("Move to Room")) == [
        f"Room {n}" for n in range(1, 6)
    ]
    assert imgui.line("Room 2").checked is True
    assert imgui.line("Room 2").enabled is False


@pytest.mark.parametrize(
    ("listed", "offered"),
    [
        ((1, 2, 3, 4, 7), (1, 2, 3, 4, 5, 7)),
        (tuple(range(1, 11)), tuple(range(1, 11))),
    ],
    ids=["the lowest unused number is added", "all ten in use"],
)
def test_move_to_room_offers_the_listed_rooms_and_one_unused(
    listed: tuple[int, ...], offered: tuple[int, ...]
) -> None:
    imgui = _drawn(FakeRooms(listed=listed))

    assert list(imgui.labels_under("Move to Room")) == [f"Room {n}" for n in offered]


def test_choosing_a_room_moves_the_selected_frame_there() -> None:
    frame = make_frame("a")
    rooms = FakeRooms(selected=_key(frame))

    _drawn(rooms, "Room 4")

    assert rooms.asked == [MoveToRoom(4)]


def test_with_nothing_selected_no_room_takes_a_click() -> None:
    imgui = _drawn(FakeRooms())

    assert imgui.line("Room 3").enabled is False


def test_a_named_room_is_listed_by_number_and_name() -> None:
    imgui = _drawn(FakeRooms(names={2: "Deploys"}))

    assert list(imgui.labels_under("Move to Room"))[1] == "Room 2 \u00b7 Deploys"
