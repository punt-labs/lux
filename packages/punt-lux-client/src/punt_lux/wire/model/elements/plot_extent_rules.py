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
        default_factory=lambda: (_SingleBarSeries(), FiniteExtent(), _FlatExtent())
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


@final
@dataclass(frozen=True, slots=True)
class _FlatExtent:
    """An axis whose data is one value keeps a range to show it in."""

    def faults(self, view: PlotView, series: tuple[PlotSeries, ...]) -> tuple[str, ...]:
        """Return a message per axis whose padding leaves a flat range no extent."""
        has_bars = any(s.series_type == "bar" for s in series)
        x, y = PlotBounds.of_x(series), PlotBounds.of_y(series)
        x_lo, x_hi = view.x_axis.limits(x.lo, x.hi)
        y_lo, y_hi = view.y_axis.limits(y.lo, y.hi, anchored_at_zero=has_bars)
        return tuple(
            self._message(name, axis, value)
            for name, axis, value, flat in (
                ("x", view.x_axis, x_lo, x_lo == x_hi),
                ("y", view.y_axis, y_lo, y_lo == y_hi),
            )
            if flat
        )

    @staticmethod
    def _message(name: str, axis: PlotAxis, value: float) -> str:
        """Return the real cause: no padding, or one too small to move ``value``."""
        if axis.padding == 0:
            return (
                f"{name}_axis.padding 0 leaves the flat {name} range no extent; "
                "give the axis a padding above 0"
            )
        return (
            f"{name}_axis.padding {axis.padding} is too small to give the flat "
            f"{name} range at {value} an extent"
        )
