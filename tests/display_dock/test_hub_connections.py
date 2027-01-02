"""The Display's Hub browser shares normal Help panel focus and close rules."""

from __future__ import annotations

from typing import TYPE_CHECKING

from tests.menu_doubles import FakeImGui

if TYPE_CHECKING:
    from tests.display_dock.dock_display import DockDisplay


def test_help_browser_reopens_one_window_and_leaves_the_tile_alone(
    dock_display: DockDisplay,
) -> None:
    display = dock_display.base
    dock_display.show("logs")
    title = "Hub connections###hub-connections"
    for _ in range(2):
        display._server._menus.render_bar(FakeImGui(("Hub connections",)))
        display.frames(5)
        assert dock_display.order().count(title) == 1
        assert display._server._keys.panel_has_focus
    dock_display.dock()
    assert not dock_display.docked()
    dock_display.close()
    assert title not in dock_display.order()
    assert dock_display.selected() == "logs"
