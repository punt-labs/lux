"""The Frames menu across Rooms: the entries and Dock All."""

from __future__ import annotations

from punt_lux.display.menus.windows_menu import WindowsMenu
from punt_lux.display.replica.address_rendering import AddressRendering
from punt_lux.display.replica.frame import Frame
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


def test_dock_all_leaves_the_frames_of_other_rooms_alone() -> None:
    here, there = make_frame("a"), make_frame("b")
    rooms = FakeRooms(homes={_key(there): 2})

    _drawn(_menu(rooms, here, there), "Dock All")

    assert (here.is_docked, there.is_docked) == (True, False)
