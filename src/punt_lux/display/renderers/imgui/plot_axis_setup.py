"""PlotAxisSetup -- pad, tick and lock one ImPlot axis from a ``PlotElement``."""

from __future__ import annotations

from typing import TYPE_CHECKING, Final, Self, final

from imgui_bundle import imgui, implot

from punt_lux.wire.model.elements.plot_bounds import PlotBounds

if TYPE_CHECKING:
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
    interactive plot sets them once and then leaves the view to the user.
    """

    _elem: PlotElement
    __slots__ = ("_elem",)

    def __new__(cls, elem: PlotElement) -> Self:
        self = super().__new__(cls)
        self._elem = elem
        return self

    def apply(self) -> None:
        """Set up the x and y axes of the plot that is currently open."""
        elem = self._elem
        x_spec, y_spec = elem.view.x_axis, elem.view.y_axis
        x, y = PlotBounds.of_x(elem.series), PlotBounds.of_y(elem.series)
        has_bars = any(s.series_type == "bar" for s in elem.series)
        self._axis(implot.ImAxis_.x1, elem.x_label, x_spec, x_spec.limits(x.lo, x.hi))
        y_limits = y_spec.limits(y.lo, y.hi, anchored_at_zero=has_bars)
        self._axis(implot.ImAxis_.y1, elem.y_label, y_spec, y_limits)

    def _axis(
        self, axis: int, label: str, spec: PlotAxis, limits: tuple[float, float]
    ) -> None:
        """Label, limit and tick one axis."""
        is_static = self._elem.view.is_static
        flags = implot.AxisFlags_.lock if is_static else implot.AxisFlags_.none
        implot.setup_axis(axis, label or None, flags)
        lo, hi = limits
        cond = imgui.Cond_.always if is_static else imgui.Cond_.once
        implot.setup_axis_limits(axis, lo, hi, cond)
        if spec.integer_ticks:
            implot.setup_axis_format(axis, _WHOLE_NUMBER_FORMAT)
        if spec.has_explicit_ticks(is_static=is_static):
            labels = list(spec.categories) or None
            implot.setup_axis_ticks(axis, list(spec.tick_values(lo, hi)), labels)
