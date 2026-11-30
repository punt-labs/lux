"""FrameSmoothness -- one frame meter shared by the frame turn and the window."""

from __future__ import annotations

from typing import Any
from unittest.mock import Mock

from punt_lux.display.frame_meter import FrameMeter
from punt_lux.display.frame_smoothness import FrameSmoothness
from punt_lux.display.frame_timing import FrameTiming
from punt_lux.display.frame_turn import FrameTurn
from punt_lux.display.perf_series import FpsSeries
from punt_lux.display.perf_window import PerfWindow
from tests.display.test_perf_window import _ImGui


class _NoChart:
    def paint(self, series: FpsSeries) -> None:
        pass


def _smoothness(ticks: list[float]) -> FrameSmoothness:
    readings = iter(ticks)
    meter = FrameMeter(
        clock=lambda: next(readings),
        idle_interval_ms=lambda: 33.3,
        is_idling=lambda: False,
    )
    window = PerfWindow(read_summary=meter.summary, chart=_NoChart())
    return FrameSmoothness(meter=meter, window=window)


def _turn_on(smoothness: FrameSmoothness) -> FrameTurn:
    sink: Any = Mock()
    return FrameTurn(
        sockets=sink,
        sender=sink,
        cross_host=None,
        queries=sink,
        timing=FrameTiming.standard(smoothness.meter),
    )


def test_opening_the_window_through_the_owner_shows_it() -> None:
    smoothness = _smoothness([1.0])
    imgui = _ImGui()

    smoothness.open_window()
    smoothness.render_window(imgui)

    assert imgui.titles == ["Performance###performance"]


def test_the_window_shows_the_frames_the_turn_swapped() -> None:
    # Three swaps are two intervals; the fourth reading is the summary's own "now".
    smoothness = _smoothness([1.0, 1.016, 1.033, 1.050])
    turn = _turn_on(smoothness)
    imgui = _ImGui()

    turn.after_swap()
    turn.after_swap()
    turn.after_swap()
    smoothness.open_window()
    smoothness.render_window(imgui)

    assert "2 frames in the last" in imgui.texts[0]
