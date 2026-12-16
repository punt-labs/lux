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
        is_static = elem.view.is_static
        x_pinned = x_spec.is_pinned(is_static=is_static)
        y_pinned = y_spec.is_pinned(is_static=is_static)
        x_visible = x_limits if x_pinned else self._viewport.x_range(x_limits)
        y_visible = y_limits if y_pinned else self._viewport.y_range(y_limits)
        self._legend()
        self._declare(implot.ImAxis_.x1, elem.x_label, x_spec)
        self._limit_and_tick(implot.ImAxis_.x1, x_spec, x_limits, x_visible)
        self._declare(implot.ImAxis_.y1, elem.y_label, y_spec)
        self._limit_and_tick(implot.ImAxis_.y1, y_spec, y_limits, y_visible)

    def _legend(self) -> None:
        """Stop a static plot's legend entries from toggling series.

        ``no_inputs`` does not reach legend entries, which would still hide a
        series on a chart whose axes are locked.
        """
        if self._elem.view.is_static:
            implot.setup_legend(
                implot.Location_.north_east, implot.LegendFlags_.no_buttons
            )

    def _declare(self, axis: int, label: str, spec: PlotAxis) -> None:
        """Label one axis and lock it when it is pinned."""
        pinned = spec.is_pinned(is_static=self._elem.view.is_static)
        flags = implot.AxisFlags_.lock if pinned else implot.AxisFlags_.none
        implot.setup_axis(axis, label or None, flags)

    def _limit_and_tick(
        self,
        axis: int,
        spec: PlotAxis,
        limits: tuple[float, float],
        visible: tuple[float, float],
    ) -> None:
        """Limit one axis to ``limits`` and tick the ``visible`` range."""
        lo, hi = limits
        pinned = spec.is_pinned(is_static=self._elem.view.is_static)
        cond = imgui.Cond_.always if pinned else imgui.Cond_.once
        implot.setup_axis_limits(axis, lo, hi, cond)
        if spec.integer_ticks:
            implot.setup_axis_format(axis, _WHOLE_NUMBER_FORMAT)
        if spec.has_explicit_ticks:
            labels = list(spec.categories) or None
            implot.setup_axis_ticks(axis, list(spec.tick_values(*visible)), labels)
