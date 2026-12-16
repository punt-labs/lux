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

A ragged series (a shape the Hub's ``validate`` already rejects) is skipped, and
bar drawing adapts to the installed ``implot.plot_bars`` signature (see
``BarSeriesPlotter``). Painting never logs: it runs every frame, so ``PlotAudit``
reports both cases once, when the scene arrives. ``LeafRenderer`` adds the shared
tooltip pass and the geometry capture around it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, final

import numpy as np
from imgui_bundle import ImVec2, imgui, implot

from punt_lux.display.renderers.imgui.leaf import LeafRenderer
from punt_lux.display.renderers.imgui.plot_axis_setup import PlotAxisSetup
from punt_lux.display.renderers.imgui.plot_viewport import PlotViewport
from punt_lux.wire.model.elements.plot import PlotElement

if TYPE_CHECKING:
    from numpy.typing import NDArray

    from punt_lux.wire.model.elements.plot_series import PlotSeries

__all__ = ["ImGuiPlotRenderer"]


@final
class ImGuiPlotRenderer(LeafRenderer[PlotElement]):
    """Paint a PlotElement's axes and every series + the shared tooltip pass."""

    __slots__ = ()

    def _paint_widget(self) -> None:
        """Paint the plot under a per-element id scope so titles never collide."""
        elem = self._elem
        # An anonymous element (id == "") has no scope of its own: it takes a key
        # no earlier plot had, so ImPlot never takes a later push for it, and a
        # private memory that lasts as long as the scene arrival does.
        if elem.id:
            key, state = elem.id, self._factory.widget_state
        else:
            entry = self._factory.plots.anonymous.of(elem)
            key, state = entry.key, entry.state
        imgui.push_id(key)
        try:
            self._paint_plot(elem, PlotViewport(state, key))
        finally:
            imgui.pop_id()

    def _paint_plot(self, elem: PlotElement, viewport: PlotViewport) -> None:
        """Open the ImPlot frame, set the axes, and paint every series."""
        size = ImVec2(elem.view.width, elem.view.height)
        if not implot.begin_plot(elem.title, size, self._plot_flags(elem)):
            return
        try:
            PlotAxisSetup(elem, viewport).apply()
            for index, series in enumerate(elem.series):
                self._plot_series(series, index)
            viewport.observe(elem)
        finally:
            implot.end_plot()

    @staticmethod
    def _plot_flags(elem: PlotElement) -> int:
        """Return the plot flags for the element's mode and series labels.

        A static chart takes no input and offers no menus. A legend appears only
        when some series has a label to show; unlabelled entries would be blank
        boxes sitting over the data.
        """
        flags = implot.Flags_.none
        if elem.view.is_static:
            flags |= (
                implot.Flags_.no_inputs
                | implot.Flags_.no_menus
                | implot.Flags_.no_box_select
            )
        if not any(s.label for s in elem.series):
            flags |= implot.Flags_.no_legend
        return flags

    def _plot_series(self, series: PlotSeries, index: int) -> None:
        """Plot one series (line / scatter / bar) from its typed coordinates.

        A ragged series is skipped here; ``PlotAudit`` logged it once when the scene
        arrived. An empty series is skipped silently -- an honest "nothing to draw".
        """
        if series.is_ragged:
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
            self._factory.plots.bars.plot(label, x_data, y_data)
