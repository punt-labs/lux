"""PerfWindow -- the Display's own window onto its frame smoothness."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any, ClassVar, Protocol, Self, final

from punt_lux.display.perf_chart import FpsChart
from punt_lux.display.perf_readout import PerfReadout
from punt_lux.display.perf_series import FpsSeries
from punt_lux.display.renderers.imgui.bar_series_plotter import BarSeriesPlotter

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.frame_window import FrameSummary

__all__ = ["PerfChart", "PerfWindow"]


class PerfChart(Protocol):
    """Something that draws the fps of each whole second."""

    def paint(self, series: FpsSeries) -> None:
        """Draw the chart for *series* inside the open window."""
        ...


@final
class PerfWindow:
    """A window the Display draws itself, opened from the Help menu.

    Summarizing the last minute sorts thousands of samples, so the window holds
    the last readout and takes a new one about once a second. A shut window reads
    nothing and composes nothing.

    ``imgui`` is typed ``Any``: imgui_bundle ships no type stubs.
    """

    REFRESH_SECONDS: ClassVar[float] = 1.0
    _WIDTH: ClassVar[float] = 460.0

    _read_summary: Callable[[], FrameSummary]
    _chart: PerfChart
    _clock: Callable[[], float]
    _open: bool
    _shown: tuple[PerfReadout, FpsSeries]  # set by the refresh before any draw
    _read_at: float
    __slots__ = ("_chart", "_clock", "_open", "_read_at", "_read_summary", "_shown")

    def __new__(
        cls,
        *,
        read_summary: Callable[[], FrameSummary],
        chart: PerfChart,
        clock: Callable[[], float] = time.monotonic,
    ) -> Self:
        self = super().__new__(cls)
        self._read_summary = read_summary
        self._chart = chart
        self._clock = clock
        self._open = False
        self._read_at = float("-inf")
        return self

    @classmethod
    def standard(cls, read_summary: Callable[[], FrameSummary]) -> Self:
        """Build the window over *read_summary*, charted as ImPlot bars."""
        return cls(read_summary=read_summary, chart=FpsChart(BarSeriesPlotter()))

    @property
    def is_open(self) -> bool:
        """Return whether the window is showing."""
        return self._open

    def open(self) -> None:
        """Show the window; the next frame reads a fresh summary."""
        self._open = True
        self._read_at = float("-inf")

    def render(self, imgui: Any) -> None:
        """Draw the window while it is open."""
        if not self._open:
            return
        self._refresh()
        imgui.set_next_window_size((self._WIDTH, 0), imgui.Cond_.first_use_ever.value)
        wants_open = True  # ImGui writes the close button's answer back
        _, still_open = imgui.begin(
            "Performance###performance", wants_open, self._flags(imgui)
        )
        try:
            if not still_open:
                self._open = False
                return
            self._draw_body(imgui)
        finally:
            imgui.end()  # a raising chart must not leave the window stack unbalanced

    def _refresh(self) -> None:
        now = self._clock()
        if now - self._read_at < self.REFRESH_SECONDS:
            return
        summary = self._read_summary()
        self._shown = (PerfReadout(summary), FpsSeries.of(summary.fps_per_second))
        self._read_at = now

    def _draw_body(self, imgui: Any) -> None:
        readout, series = self._shown
        for line in readout.lines():
            imgui.text(line)
        if not series:
            return
        imgui.separator()
        self._chart.paint(series)

    @staticmethod
    def _flags(imgui: Any) -> int:
        flags = imgui.WindowFlags_
        return int(flags.no_collapse.value | flags.always_auto_resize.value)
