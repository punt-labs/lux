"""Docking frame after frame while a panel is open behind the focused frame."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from tests.display_dock.dock_display import DockDisplay

_PANELS = ("keys", "performance")


def _three_tiles_and_a_panel(display: DockDisplay, panel: str) -> None:
    for frame in ("logs", "tests", "build"):
        display.show(frame)
    server = display.base._server
    if panel == "keys":
        server._keys.open_panel()
    else:
        server._smoothness.open_window()
    display.base.frames(5)


def _click_build(display: DockDisplay) -> None:
    # The panels are centred, so click the tile well away from the middle.
    size = display.base.frame_window("build").size
    display.base.click_in("build", dx=size.x - 20, dy=size.y - 20)
    display.base.frames(3)


@pytest.mark.parametrize("panel", _PANELS)
def test_two_dock_presses_dock_two_frames(
    dock_display: DockDisplay, panel: str
) -> None:
    _three_tiles_and_a_panel(dock_display, panel)
    _click_build(dock_display)

    dock_display.dock()
    dock_display.dock()

    assert len(dock_display.docked()) == 2


@pytest.mark.parametrize("panel", _PANELS)
def test_close_after_dock_leaves_the_panel_open(
    dock_display: DockDisplay, panel: str
) -> None:
    _three_tiles_and_a_panel(dock_display, panel)
    _click_build(dock_display)
    title = (
        "Keyboard shortcuts###keys"
        if panel == "keys"
        else "Display performance###performance"
    )

    dock_display.dock()
    dock_display.close()

    assert title in dock_display.order()


@pytest.mark.parametrize("panel", _PANELS)
def test_the_keys_go_to_the_frame_the_border_names(
    dock_display: DockDisplay, panel: str
) -> None:
    _three_tiles_and_a_panel(dock_display, panel)
    _click_build(dock_display)

    dock_display.dock()

    focused = dock_display.base.focused_window_name()
    assert focused.endswith(f"\x1f{dock_display.selected()}")


def test_a_panel_keeps_focus_when_the_selected_frame_is_taken_away(
    dock_display: DockDisplay,
) -> None:
    _three_tiles_and_a_panel(dock_display, "keys")
    _click_build(dock_display)
    dock_display.click_title("Keyboard shortcuts###keys")

    dock_display.base._server._scenes.minimize("build")
    dock_display.base.frames(5)

    assert dock_display.base.focused_window_name() == "Keyboard shortcuts###keys"
