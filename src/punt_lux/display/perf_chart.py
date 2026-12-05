"""FpsChart -- the last minute of frames per second, as ImPlot bars."""

from __future__ import annotations

from typing import TYPE_CHECKING, Final, Self, final

from imgui_bundle import ImVec2, implot

from punt_lux.display.renderers.imgui.bar_series_plotter import BarSeriesPlotter

if TYPE_CHECKING:
    from punt_lux.display.perf_series import FpsSeries

__all__ = ["FpsChart"]

_HEIGHT: Final = 160.0


@final
class FpsChart:
    """Draw a readout's fps series: seconds ago along x, frames per second up y.

    A stalled second is a bar of zero height, so a hitch shows as a gap in the row.
    """

    _plotter: BarSeriesPlotter
    __slots__ = ("_plotter",)

    def __new__(cls, plotter: BarSeriesPlotter) -> Self:
        self = super().__new__(cls)
        self._plotter = plotter
        return self

    def paint(self, series: FpsSeries) -> None:
        """Draw the chart inside the open window; no whole second means no chart."""
        if not series or not implot.begin_plot("##fps_history", ImVec2(-1, _HEIGHT)):
            return
        try:
            self._draw(series, positioned=self._plotter.takes_explicit_x)
        finally:
            implot.end_plot()

    def _draw(self, series: FpsSeries, *, positioned: bool) -> None:
        """Set the axes for the binding's x handling, then plot the bars."""
        implot.setup_axes("seconds ago" if positioned else "seconds", "fps")
        x_lo, x_hi = series.x_limits(positioned=positioned)
        implot.setup_axis_limits(implot.ImAxis_.x1, x_lo, x_hi, implot.Cond_.always)
        implot.setup_axis_limits(
            implot.ImAxis_.y1, 0.0, series.y_max, implot.Cond_.always
        )
        self._plotter.plot("fps", series.x_for(positioned=positioned), series.y_data)
