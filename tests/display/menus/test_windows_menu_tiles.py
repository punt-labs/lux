"""The Frames menu carries no keyboard command; the Keys panel lists them."""

from __future__ import annotations

from punt_lux.display.menus.entries import MenuItem
from punt_lux.display.menus.model import Submenu
from punt_lux.display.menus.windows_menu import WindowsMenu
from punt_lux.display.replica.address_rendering import AddressRendering
from punt_lux.display.replica.frame import Frame
from punt_lux.display.replica.frame_visibility import FrameVisibility
from punt_lux.wire.model.identity import HubId
from tests.menu_doubles import FakeImGui, FakeRooms, ignore, make_frame

_KEY_COMMANDS = {
    "New Terminal",
    "Close",
    "Close Frame",
    "Float",
    "Float Frame",
    "Tile Frame",
    "Full Screen",
    "Focus Left",
    "Focus Up",
    "Focus Right",
    "Focus Down",
    "Swap Left",
    "Swap Right",
    "Swap Up",
    "Swap Down",
    "Toggle Split",
}


def _frames() -> WindowsMenu:
    return WindowsMenu(
        get_all=list,
        addressing=AddressRendering(),
        on_tile_all=ignore,
        can_tile=lambda: False,
        on_raise_frame=ignore,
        rooms=FakeRooms(),
    )


def test_the_menu_is_named_frames() -> None:
    assert _frames().section().label == "Frames"


def test_no_keyboard_command_is_a_menu_entry() -> None:
    section = _frames().section()
    labels = {e.label for e in section.entries if isinstance(e, MenuItem)}
    assert labels.isdisjoint(_KEY_COMMANDS)


def test_the_menu_is_dock_undock_tile_all() -> None:
    section = _frames().section()
    labels = [e.label for e in section.entries if isinstance(e, MenuItem)]
    assert labels == ["Dock All", "Undock All", "Tile All"]
    assert [e.label for e in section.entries if isinstance(e, Submenu)] == [
        "Move to Room"
    ]


def test_no_command_names_a_frame_or_a_window() -> None:
    section = _frames().section()
    labels = [e.label for e in section.entries if isinstance(e, MenuItem)]
    assert not any("Frame" in label or "Window" in label for label in labels)


_HUB_A = HubId("pembroke", 100)
_HUB_B = HubId("okinos", 200)


def test_dock_all_and_undock_all_see_both_hubs_frames_under_one_id() -> None:
    first = make_frame("board", hub=_HUB_A, visibility=FrameVisibility.DOCKED)
    second = make_frame("board", hub=_HUB_B, visibility=FrameVisibility.DOCKED)
    menu = WindowsMenu(
        get_all=lambda: [first, second],
        addressing=AddressRendering(),
        on_tile_all=ignore,
        can_tile=lambda: False,
        on_raise_frame=ignore,
        rooms=FakeRooms(),
    )

    imgui = FakeImGui(("Undock All",))
    menu.section().render(imgui)

    assert imgui.line("Undock All").enabled is True
    assert (first.is_docked, second.is_docked) == (False, False)


def _entry_labels(menu: WindowsMenu) -> list[str]:
    imgui = FakeImGui()
    menu.section().render(imgui)
    return list(imgui.labels_under("Frames"))


def _menu_of(*frames: Frame) -> WindowsMenu:
    return WindowsMenu(
        get_all=lambda: list(frames),
        addressing=AddressRendering(),
        on_tile_all=ignore,
        can_tile=lambda: False,
        on_raise_frame=ignore,
        rooms=FakeRooms(),
    )


def test_a_docked_frames_entry_carries_the_docked_suffix() -> None:
    docked = make_frame("a", title="Music", visibility=FrameVisibility.DOCKED)
    shown = make_frame("b", title="Notes")
    labels = _entry_labels(_menu_of(docked, shown))
    assert labels[-2:] == ["Music ▾", "Notes"]


def test_two_hubs_sharing_a_frame_id_each_get_an_entry() -> None:
    first = make_frame("board", title="Alpha", hub=_HUB_A)
    second = make_frame("board", title="Beta", hub=_HUB_B)
    labels = _entry_labels(_menu_of(first, second))
    assert labels[-2:] == ["Alpha", "Beta"]
