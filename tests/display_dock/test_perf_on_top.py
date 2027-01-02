"""The Performance window's place in front of the tiles, on a real ImGui display."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tests.display_dock.dock_display import DockDisplay

_PERF = "Display performance###performance"


def _open_perf(display: DockDisplay) -> None:
    display.show("logs")
    display.show("tests")
    display.base._server._smoothness.open_window()
    display.base.frames(5)


def _is_above(display: DockDisplay, upper: str, *lower: str) -> bool:
    order = display.order()
    named = [i for i, n in enumerate(order) if n.endswith(lower)]
    return order.index(upper) > max(named)


def _focus_perf_lost_to(display: DockDisplay, frame: str) -> None:
    display.base.click_in(frame, dx=20, dy=40)
    display.base.frames(3)


def test_it_stays_above_the_tiles_after_a_click_on_one(
    dock_display: DockDisplay,
) -> None:
    _open_perf(dock_display)

    _focus_perf_lost_to(dock_display, "logs")

    assert _is_above(dock_display, _PERF, "\x1flogs", "\x1ftests")


def test_it_stays_above_the_tiles_after_a_new_tile(dock_display: DockDisplay) -> None:
    _open_perf(dock_display)

    dock_display.show("build")

    assert _is_above(dock_display, _PERF, "\x1flogs", "\x1ftests", "\x1fbuild")


def test_it_stays_above_the_tiles_after_a_focus_move(
    dock_display: DockDisplay,
) -> None:
    _open_perf(dock_display)

    dock_display.select("logs")

    assert _is_above(dock_display, _PERF, "\x1flogs", "\x1ftests")


def test_choosing_it_again_gives_it_focus(dock_display: DockDisplay) -> None:
    _open_perf(dock_display)
    _focus_perf_lost_to(dock_display, "logs")

    dock_display.base._server._smoothness.open_window()
    dock_display.base.frames(5)

    assert dock_display.base.focused_window_name() == _PERF


def test_an_open_popup_stays_above_it(dock_display: DockDisplay) -> None:
    _open_perf(dock_display)
    dock_display.base.show_modal("ask", frame="logs")
    dock_display.base.frames(6)

    assert _is_above(dock_display, "ask###ask", _PERF)


def test_the_keys_panel_opened_after_it_is_above_it(
    dock_display: DockDisplay,
) -> None:
    _open_perf(dock_display)

    dock_display.base._server._keys.open_panel()
    dock_display.base.frames(5)

    assert _is_above(dock_display, "Keyboard shortcuts###keys", _PERF)
