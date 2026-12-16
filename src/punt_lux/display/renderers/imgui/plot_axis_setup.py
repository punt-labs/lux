"""PlotAxisSetup -- pad, tick and lock one ImPlot axis from a ``PlotElement``."""

from __future__ import annotations

from typing import TYPE_CHECKING, Final, Self, final

from imgui_bundle import imgui, implot

from punt_lux.wire.model.elements.plot_bounds import PlotBounds

if TYPE_CHECKING:
    from punt_lux.display.renderers.imgui.plot_viewport import PlotViewport
    from punt_lux.wire.model.elements.plot import PlotElement
    from punt_lux.wire.model.elements.plot_axis import PlotAxis

__all__ = ["PlotAxisSetup"]

_WHOLE_NUMBER_FORMAT: Final = "%.0f"


@final
class PlotAxisSetup:
    """Forward one axis's limits, ticks and lock to ImPlot, inside ``begin_plot``.

    The limit and tick arithmetic lives on ``PlotAxis``; this class only knows
    which ImPlot call carries each answer. A static plot pins its limits every
    frame and locks the axis, so drag and scroll cannot move them; an
    interactive plot sets them once and then leaves the view to the user. Whole-
    number ticks follow the user's view: they are placed inside the range the
    plot painted last frame, which the viewport remembers.
    """

    _elem: PlotElement
    _viewport: PlotViewport
    __slots__ = ("_elem", "_viewport")

    def __new__(cls, elem: PlotElement, viewport: PlotViewport) -> Self:
        self = super().__new__(cls)
        self._elem = elem
        self._viewport = viewport
        return self

    def apply(self) -> None:
        """Set up the x and y axes of the plot that is currently open."""
        elem = self._elem
        x_spec, y_spec = elem.view.x_axis, elem.view.y_axis
        x, y = PlotBounds.of_x(elem.series), PlotBounds.of_y(elem.series)
        has_bars = any(s.series_type == "bar" for s in elem.series)
        x_limits = x_spec.limits(x.lo, x.hi)
        y_limits = y_spec.limits(y.lo, y.hi, anchored_at_zero=has_bars)
        self._legend()
        self._declare(implot.ImAxis_.x1, elem.x_label, x_spec)
        self._tick(
            implot.ImAxis_.x1, x_spec, self._limit(implot.ImAxis_.x1, x_spec, x_limits)
        )
        self._declare(implot.ImAxis_.y1, elem.y_label, y_spec)
        self._tick(
            implot.ImAxis_.y1, y_spec, self._limit(implot.ImAxis_.y1, y_spec, y_limits)
        )
        self._viewport.configure(x=x_limits, y=y_limits)

    def _legend(self) -> None:
        """Place the legend to the right of the plot, outside the data area.

        Inside the plot it covers the series' first points; above it, it pushes
        the title down and takes height from the plot. A static plot's
        entries also stop toggling their series: ``no_inputs`` does not reach
        legend entries, which would still hide a series on a locked chart.
        """
        flags = implot.LegendFlags_.outside
        if self._elem.view.is_static:
            flags |= implot.LegendFlags_.no_buttons
        implot.setup_legend(implot.Location_.east, flags)

    def _declare(self, axis: int, label: str, spec: PlotAxis) -> None:
        """Label one axis and lock it when it is pinned."""
        pinned = spec.is_pinned(is_static=self._elem.view.is_static)
        flags = implot.AxisFlags_.lock if pinned else implot.AxisFlags_.none
        implot.setup_axis(axis, label or None, flags)

    def _limit(
        self, axis: int, spec: PlotAxis, limits: tuple[float, float]
    ) -> tuple[float, float]:
        """Limit one axis to ``limits`` and return the range it will show.

        The limits are imposed when the axis is pinned, or when the producer
        changed them and the viewer has not moved the view; otherwise ImPlot
        keeps the viewer's pan and zoom.
        """
        pinned = spec.is_pinned(is_static=self._elem.view.is_static)
        imposed = pinned or self._viewport.restarts(axis, limits)
        cond = imgui.Cond_.always if imposed else imgui.Cond_.once
        implot.setup_axis_limits(axis, *limits, cond)
        return limits if imposed else self._viewport.range(axis, limits)

    @staticmethod
    def _tick(axis: int, spec: PlotAxis, visible: tuple[float, float]) -> None:
        """Format one axis and place its explicit ticks inside ``visible``."""
        if spec.integer_ticks:
            implot.setup_axis_format(axis, _WHOLE_NUMBER_FORMAT)
        if spec.has_explicit_ticks:
            labels = list(spec.categories) or None
            implot.setup_axis_ticks(axis, list(spec.tick_values(*visible)), labels)
