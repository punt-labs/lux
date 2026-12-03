# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownArgumentType=false, reportMissingModuleSource=false
"""ImGuiPlotRenderer — Renderer-Protocol adapter for ``PlotElement``.

A display-only leaf that paints a 2D chart through ImPlot: axis setup and the
per-series line / scatter / bar dispatch, keyed so labels and titles render
verbatim while every item and plot still gets a distinct ImGui id. This migration
moves *where* the paint lives (the ABC leaf path, fork-don't-mix) and *who*
validates a series (the Hub, via ``PlotSeries``/``PlotElement.validate``), not how
ImPlot is driven. A typed ``PlotSeries`` carries a string label, so the label
``TypeError`` that used to fault mid-render is now impossible past decode.

Two silent-failure guards make the remaining defense-in-depth visible rather than
quiet: a ragged series (a shape the Hub's ``validate`` already rejects) is skipped
*and logged*, so if the branch ever fires the Hub gap is traceable instead of
silently rendering partial data as complete; and bar drawing adapts to the
installed ``implot.plot_bars`` signature (see ``BarSeriesPlotter``) and warns when
a y-only binding cannot honor explicit x-coordinates. ``LeafRenderer`` adds the
shared tooltip pass and the geometry capture around it.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, ClassVar, final

import numpy as np
from imgui_bundle import ImVec2, imgui, implot

from punt_lux.display.renderers.imgui.leaf import LeafRenderer
from punt_lux.display.renderers.imgui.warn_once import WarnOnce
from punt_lux.wire.model.elements.plot import PlotElement

if TYPE_CHECKING:
    from numpy.typing import NDArray

    from punt_lux.wire.model.elements.plot_series import PlotSeries

__all__ = ["ImGuiPlotRenderer"]

logger = logging.getLogger(__name__)


@final
class ImGuiPlotRenderer(LeafRenderer[PlotElement]):
    """Paint a PlotElement's axes and every series + the shared tooltip pass."""

    # One memory for the process: the Display builds a renderer for every frame,
    # so a per-renderer set would warn again each frame.
    _ragged_warned: ClassVar[WarnOnce] = WarnOnce()
    __slots__ = ()

    def _paint_widget(self) -> None:
        """Paint the plot under a per-element id scope so titles never collide."""
        elem = self._elem
        # An anonymous element (id == "") would push an empty scope, colliding
        # two same-title plots; fall back to object identity, stable within a
        # scene generation, so anonymous plots render collision-free.
        imgui.push_id(elem.id or f"anon-{id(elem)}")
        try:
            self._paint_plot(elem)
        finally:
            imgui.pop_id()

    def _paint_plot(self, elem: PlotElement) -> None:
        """Open the ImPlot frame, set the axes, and paint every series."""
        if not implot.begin_plot(elem.title, ImVec2(elem.width, elem.height)):
            return
        try:
            self._setup_axes(elem)
            for index, series in enumerate(elem.series):
                self._plot_series(series, index)
        finally:
            implot.end_plot()

    @staticmethod
    def _setup_axes(elem: PlotElement) -> None:
        """Label the axes when the element names either of them."""
        if elem.x_label or elem.y_label:
            implot.setup_axes(elem.x_label or "", elem.y_label or "")

    def _warn_ragged(self, series: PlotSeries, index: int) -> None:
        """Log a skipped ragged series once: the Hub's validate gate has a gap."""
        if not self._ragged_warned.first((self._elem.id, index, series.label)):
            return
        logger.warning(
            "plot %r series[%d] %r is ragged (x=%d, y=%d) and was skipped; "
            "the Hub validate gate should have rejected it",
            self._elem.id,
            index,
            series.label,
            len(series.x),
            len(series.y),
        )

    def _plot_series(self, series: PlotSeries, index: int) -> None:
        """Plot one series (line / scatter / bar) from its typed coordinates.

        A ragged series is skipped *and logged*: the Hub's ``validate`` gate should
        have rejected it, so a fired warning means that gate has a gap, not that
        partial data is silently drawn as complete. An empty series is skipped
        silently -- an honest "nothing to draw".
        """
        if series.is_ragged:
            self._warn_ragged(series, index)
            return
        x_data = np.array(series.x, dtype=np.float64)
        y_data = np.array(series.y, dtype=np.float64)
        if len(x_data) == 0 or len(y_data) == 0:
            return
        imgui.push_id(index)
        try:
            self._draw(series, x_data, y_data)
        finally:
            imgui.pop_id()

    def _draw(
        self,
        series: PlotSeries,
        x_data: NDArray[np.float64],
        y_data: NDArray[np.float64],
    ) -> None:
        """Issue the ImPlot call for one series type with the raw label."""
        label = series.label
        if series.series_type == "line":
            implot.plot_line(label, x_data, y_data)
        elif series.series_type == "scatter":
            implot.plot_scatter(label, x_data, y_data)
        elif series.series_type == "bar":
            self._factory.bar_plotter.plot(label, x_data, y_data)
