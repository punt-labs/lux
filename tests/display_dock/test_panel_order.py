"""Which of the Display's own panels is in front, on a real ImGui display."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from tests.display_dock.dock_display import DockDisplay

_KEYS = "Keyboard shortcuts###keys"
_PERF = "Display performance###performance"


@pytest.fixture
def both_open(dock_display: DockDisplay) -> DockDisplay:
    """Keys opened first, then Performance."""
    dock_display.show("logs")
    dock_display.show("tests")
    dock_display.base._server._keys.open_panel()
    dock_display.base.frames(5)
    dock_display.base._server._smoothness.open_window()
    dock_display.base.frames(5)
    return dock_display


def _panels(display: DockDisplay) -> list[str]:
    return [n for n in display.order() if n in (_KEYS, _PERF)]


def test_the_one_opened_last_is_in_front(both_open: DockDisplay) -> None:
    assert _panels(both_open) == [_KEYS, _PERF]


def test_the_one_clicked_last_is_in_front(both_open: DockDisplay) -> None:
    both_open.click_title(_KEYS)

    assert _panels(both_open) == [_PERF, _KEYS]


def test_a_click_on_a_tile_leaves_both_above_it(both_open: DockDisplay) -> None:
    both_open.base.click_in("logs", dx=20, dy=40)
    both_open.base.frames(3)

    assert both_open.order()[-2:] == [_KEYS, _PERF]
