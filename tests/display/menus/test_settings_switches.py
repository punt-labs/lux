"""Lux > Settings holds the Tile Frames and Frame Names switches, not Windows."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

from punt_lux.display.menus.help_menu import HelpMenu
from punt_lux.display.menus.own_menus import OwnMenus
from punt_lux.display.replica.address_rendering import AddressRendering
from tests.menu_doubles import (
    FakeChrome,
    FakeImGui,
    FakeRooms,
    FakeSettings,
    ignore,
)

if TYPE_CHECKING:
    from collections.abc import Callable


def _own(
    *,
    tiling: bool = True,
    names: bool = True,
    on_toggle_tiling: Callable[[], None] = ignore,
    on_toggle_names: Callable[[], None] = ignore,
) -> OwnMenus:
    return OwnMenus(
        settings=FakeSettings(
            get_names_shown=lambda: names, on_names_toggled=on_toggle_names
        ),
        get_all_frames=list,
        addressing=AddressRendering(),
        on_tile_all=ignore,
        can_tile_all=lambda: False,
        is_tiling=lambda: tiling,
        on_toggle_tiling=on_toggle_tiling,
        on_raise_frame=ignore,
        help_menu=HelpMenu(ignore, ignore, ignore),
        chrome=FakeChrome(),
        rooms=FakeRooms(),
    )


def _drawn(own: OwnMenus, *, clicks: tuple[str, ...] = ()) -> FakeImGui:
    imgui = FakeImGui(clicks)
    own.lux_section().render(cast("Any", imgui))
    return imgui


def _windows_labels(own: OwnMenus) -> list[str]:
    imgui = FakeImGui()
    own.chrome_sections()[0].render(cast("Any", imgui))
    return [line.label for line in imgui.lines]


def test_settings_holds_both_switches() -> None:
    imgui = _drawn(_own())
    assert imgui.line("Tile Frames").path == ("Lux", "Settings")
    assert imgui.line("Frame Names").path == ("Lux", "Settings")


def test_the_frames_menu_no_longer_holds_tile_frames() -> None:
    labels = _windows_labels(_own())
    assert "Tile Frames" not in labels
    assert "Frame Names" not in labels
    assert "Full Screen" not in labels
    assert "Float" not in labels


def test_the_switches_show_the_state_they_read() -> None:
    on = _drawn(_own(tiling=True, names=True))
    off = _drawn(_own(tiling=False, names=False))
    assert on.line("Frame Names").checked is True
    assert off.line("Frame Names").checked is False
    assert on.line("Tile Frames").checked is True
    assert off.line("Tile Frames").checked is False


def test_choosing_each_switch_runs_its_own_toggle() -> None:
    seen: list[str] = []
    own = _own(
        on_toggle_tiling=lambda: seen.append("tiling"),
        on_toggle_names=lambda: seen.append("names"),
    )
    _drawn(own, clicks=("Frame Names",))
    _drawn(own, clicks=("Tile Frames",))
    assert seen == ["names", "tiling"]
