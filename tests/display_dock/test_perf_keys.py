"""The frame keys while the Performance window has focus."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from tests.display_dock.dock_display import DockDisplay


@pytest.fixture
def focused_perf(dock_display: DockDisplay) -> DockDisplay:
    dock_display.show("logs")
    dock_display.show("tests")
    dock_display.base._server._smoothness.open_window()
    dock_display.base.frames(5)
    return dock_display


def _perf_is_open(display: DockDisplay) -> bool:
    return "Display performance###performance" in display.order()


def test_close_shuts_performance(focused_perf: DockDisplay) -> None:
    focused_perf.close()

    assert not _perf_is_open(focused_perf)


def test_close_leaves_the_frames_behind_it(focused_perf: DockDisplay) -> None:
    focused_perf.close()

    frames = focused_perf.base._server._scenes.all_frames()

    assert {"logs", "tests"} <= {f.frame_id for f in frames}


def test_dock_does_nothing(focused_perf: DockDisplay) -> None:
    focused_perf.dock()

    assert focused_perf.docked() == set()
