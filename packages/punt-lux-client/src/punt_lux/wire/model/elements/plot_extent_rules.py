"""View rules — checks of the whole set of series a ``PlotView`` draws."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol, final

from punt_lux.wire.model.elements.plot_bounds import PlotBounds

if TYPE_CHECKING:
    from punt_lux.wire.model.elements.plot_axis import PlotAxis
    from punt_lux.wire.model.elements.plot_series import PlotSeries
    from punt_lux.wire.model.elements.plot_view import PlotView

__all__ = ["FiniteExtent", "ViewRule", "ViewRules"]


class ViewRule(Protocol):
    """One check of every series a view draws, taken together."""

    def faults(self, view: PlotView, series: tuple[PlotSeries, ...]) -> tuple[str, ...]:
        """Return this rule's messages for ``series``; empty when it passes."""
        ...


@final
@dataclass(frozen=True, slots=True)
class ViewRules:
    """The ordered rules a view applies to all of its series at once."""

    rules: tuple[ViewRule, ...] = field(
        default_factory=lambda: (_SingleBarSeries(), FiniteExtent())
    )

    def faults(self, view: PlotView, series: tuple[PlotSeries, ...]) -> tuple[str, ...]:
        """Return every rule's messages, in rule order."""
        return tuple(f for rule in self.rules for f in rule.faults(view, series))


@final
@dataclass(frozen=True, slots=True)
class _SingleBarSeries:
    """A plot draws at most one bar series: two would overdraw the same slots."""

    def faults(self, view: PlotView, series: tuple[PlotSeries, ...]) -> tuple[str, ...]:
        """Return a message naming each bar series after the first."""
        del view  # the rule reads only the series
        bars = [(i, s) for i, s in enumerate(series) if s.series_type == "bar"]
        return tuple(
            f"series[{i}] {s.label!r}: a plot draws one bar series; "
            f"series[{bars[0][0]}] is already a bar series"
            for i, s in bars[1:]
        )


@final
@dataclass(frozen=True, slots=True)
class FiniteExtent:
    """Each axis range, padded, stays a finite number the renderer can step over."""

    def faults(self, view: PlotView, series: tuple[PlotSeries, ...]) -> tuple[str, ...]:
        """Return a message per axis whose data span or padded limits overflow."""
        has_bars = any(s.series_type == "bar" for s in series)
        return tuple(
            fault
            for fault in (
                self._fault("x", view.x_axis, PlotBounds.of_x(series)),
                self._fault(
                    "y", view.y_axis, PlotBounds.of_y(series), anchored=has_bars
                ),
            )
            if fault
        )

    @staticmethod
    def _fault(
        name: str, axis: PlotAxis, extent: PlotBounds, *, anchored: bool = False
    ) -> str:
        """Return why ``extent`` cannot be framed on ``axis``, or ``""`` if it can."""
        if not math.isfinite(extent.hi - extent.lo):
            return f"{name} values span a range too wide to plot"
        lo, hi = axis.limits(extent.lo, extent.hi, anchored_at_zero=anchored)
        if math.isfinite(lo) and math.isfinite(hi) and math.isfinite(hi - lo):
            return ""
        return f"{name}_axis.padding is too large for the {name} range"
