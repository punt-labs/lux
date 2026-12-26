"""The Frames menu across Rooms: the entries, Move to Room and Dock All."""

from __future__ import annotations

from punt_lux.display.menus.windows_menu import WindowsMenu
from punt_lux.display.replica.address_rendering import AddressRendering
from punt_lux.display.replica.frame import Frame
from punt_lux.display.tiling.tile_action import MoveToRoom
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from tests.menu_doubles import FakeImGui, FakeRooms, ignore, make_frame


def _menu(rooms: FakeRooms, *frames: Frame) -> WindowsMenu:
    return WindowsMenu(
        get_all=lambda: list(frames),
        addressing=AddressRendering(),
        on_tile_all=ignore,
        can_tile=lambda: False,
        on_raise_frame=ignore,
        rooms=rooms,
    )


def _key(frame: Frame) -> HubScopedKey:
    return HubScopedKey(frame.hub, frame.frame_id)


def _drawn(menu: WindowsMenu, *clicks: str) -> FakeImGui:
    imgui = FakeImGui(clicks)
    menu.section().render(imgui)
    return imgui


def test_a_frame_in_another_room_is_listed_with_its_room_number() -> None:
    here = make_frame("a", title="Notes")
    there = make_frame("b", title="Deploys")
    rooms = FakeRooms(homes={_key(there): 3})

    labels = _drawn(_menu(rooms, here, there)).labels_under("Frames")

    assert list(labels)[-2:] == ["Notes", "Deploys · 3"]


def test_move_to_room_lists_the_offered_rooms_and_checks_the_current_one() -> None:
    frame = make_frame("a")
    imgui = _drawn(_menu(FakeRooms(current=2, selected=_key(frame)), frame))

    assert list(imgui.labels_under("Frames", "Move to Room")) == [
        f"Room {n}" for n in range(1, 6)
    ]
    assert imgui.line("Room 2").checked is True
    assert imgui.line("Room 2").enabled is False


def test_choosing_a_room_moves_the_selected_frame_there() -> None:
    frame = make_frame("a")
    rooms = FakeRooms(selected=_key(frame))

    _drawn(_menu(rooms, frame), "Room 4")

    assert rooms.asked == [MoveToRoom(4)]


def test_with_nothing_selected_no_room_takes_a_click() -> None:
    imgui = _drawn(_menu(FakeRooms()))

    assert imgui.line("Room 3").enabled is False


def test_dock_all_leaves_the_frames_of_other_rooms_alone() -> None:
    here, there = make_frame("a"), make_frame("b")
    rooms = FakeRooms(homes={_key(there): 2})

    _drawn(_menu(rooms, here, there), "Dock All")

    assert (here.is_docked, there.is_docked) == (True, False)
