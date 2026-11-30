"""FpsChart -- the last minute of frames per second, as ImPlot bars."""

from __future__ import annotations

from typing import TYPE_CHECKING, Final, final

import numpy as np
from imgui_bundle import ImVec2, implot

from punt_lux.display.renderers.imgui.bar_series_plotter import BarSeriesPlotter

if TYPE_CHECKING:
    from punt_lux.display.perf_readout import PerfReadout

__all__ = ["FpsChart"]

_HEIGHT: Final = 160.0


@final
class FpsChart:
    """Draw a readout's fps series: seconds ago along x, frames per second up y.

    A stalled second is a bar of zero height, so a hitch shows as a gap in the row.
    """

    __slots__ = ()

    def paint(self, readout: PerfReadout) -> None:
        """Draw the chart inside the open window; a window with no frames has none."""
        if readout.is_empty:
            return
        if not implot.begin_plot("##fps_history", ImVec2(-1, _HEIGHT)):
            return
        try:
            implot.setup_axes("seconds ago", "fps")
            seconds_ago = readout.seconds_ago()
            implot.setup_axis_limits(
                implot.ImAxis_.x1, seconds_ago[0] - 1.0, 0.0, implot.Cond_.always
            )
            implot.setup_axis_limits(
                implot.ImAxis_.y1, 0.0, readout.y_max(), implot.Cond_.always
            )
            x_data = np.array(seconds_ago, dtype=np.float64)
            y_data = np.array(readout.fps(), dtype=np.float64)
            BarSeriesPlotter.shared().plot("fps", x_data, y_data)
        finally:
            implot.end_plot()
