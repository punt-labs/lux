"""The Windows menu lists each tile action with its chord as the shortcut."""

from __future__ import annotations

from punt_lux.display.keys.chord import Platform
from punt_lux.display.keys.key_layout import KeyLayout
from punt_lux.display.keys.shortcut import Shortcut
from punt_lux.display.menus.entries import MenuItem
from punt_lux.display.menus.windows_menu import WindowsMenu
from punt_lux.display.replica.address_rendering import AddressRendering
from punt_lux.display.tiling.tile_action import TileAction
from tests.menu_doubles import FakeChrome, FakeImGui, ignore


def _windows(applied: list[TileAction], *, tiling: bool = True) -> WindowsMenu:
    return WindowsMenu(
        get_frames=dict,
        get_docked=list,
        addressing=AddressRendering(),
        on_clear_all=ignore,
        on_fit_all=ignore,
        is_tiling=lambda: tiling,
        on_toggle_tiling=ignore,
        on_tile_action=applied.append,
        on_raise_frame=ignore,
        chrome=FakeChrome(),
        layout=KeyLayout.defaults(Platform.OTHER),
    )


def _items(applied: list[TileAction]) -> dict[str, MenuItem]:
    section = _windows(applied).section()
    return {e.label: e for e in section.entries if isinstance(e, MenuItem)}


def _shortcut(item: MenuItem) -> str:
    return next(item.bindings()).shortcut.shortcut


def test_close_is_listed_with_its_chord() -> None:
    item = _items([])["Close"]
    assert Shortcut.shown(_shortcut(item), Platform.OTHER) == "Ctrl+Shift+W"
    assert Shortcut.shown(_shortcut(item), Platform.MAC) == "Cmd+W"


def test_every_tile_action_has_a_menu_item() -> None:
    applied: list[TileAction] = []
    for item in _items(applied).values():
        for binding in item.bindings():
            binding.action()
    assert set(applied) == set(TileAction)


def test_swap_is_listed_under_its_home_end_chord() -> None:
    item = _items([])["Swap Left"]
    assert Shortcut.shown(_shortcut(item), Platform.OTHER) == "Ctrl+Shift+Home"


def test_tile_items_except_close_are_dim_while_tiling_is_off() -> None:
    imgui = FakeImGui()
    _windows([], tiling=False).section().render(imgui)
    assert imgui.line("Close").enabled is True
    assert imgui.line("Focus Left").enabled is False
    assert imgui.line("Full Screen").enabled is False


def test_tile_items_are_live_while_tiling_is_on() -> None:
    imgui = FakeImGui()
    _windows([]).section().render(imgui)
    assert imgui.line("Focus Left").enabled is True
