"""The Windows menu lists each tile action and shows no key beside it."""

from __future__ import annotations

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
        on_tile_action=applied.append,
        on_raise_frame=ignore,
        chrome=FakeChrome(),
    )


def test_no_windows_menu_item_shows_a_key() -> None:
    imgui = FakeImGui()
    _windows([]).section().render(imgui)
    assert [line.shortcut for line in imgui.lines if line.shortcut] == []


def test_every_tile_action_has_a_menu_item() -> None:
    applied: list[TileAction] = []
    section = _windows(applied).section()
    labels = [e.label for e in section.entries if isinstance(e, MenuItem)]
    section.render(FakeImGui(labels))
    assert set(applied) == set(TileAction)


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
