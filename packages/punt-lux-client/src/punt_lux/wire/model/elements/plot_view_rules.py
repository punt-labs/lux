"""View rules — one check, one message, for a series drawn in a ``PlotView``."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol, final

if TYPE_CHECKING:
    from punt_lux.wire.model.elements.plot_series import PlotSeries
    from punt_lux.wire.model.elements.plot_view import PlotView

__all__ = [
    "BarCategories",
    "Ragged",
    "SeriesRule",
    "SeriesRules",
    "XAxisData",
    "YAxisData",
]


class SeriesRule(Protocol):
    """One check of a series against the view it is drawn in."""

    def faults(self, view: PlotView, series: PlotSeries) -> tuple[str, ...]:
        """Return this rule's messages for ``series``; empty when it passes."""
        ...


@final
@dataclass(frozen=True, slots=True)
class SeriesRules:
    """The ordered rules a view applies to every series it draws."""

    rules: tuple[SeriesRule, ...] = field(
        default_factory=lambda: (Ragged(), XAxisData(), YAxisData(), BarCategories())
    )

    def problems(
        self, view: PlotView, series: tuple[PlotSeries, ...]
    ) -> tuple[str, ...]:
        """Return one message per fault, each naming its series by index and label."""
        return tuple(
            f"series[{i}] {s.label!r}: {fault}"
            for i, s in enumerate(series)
            for fault in self._faults(view, s)
        )

    def _faults(self, view: PlotView, series: PlotSeries) -> tuple[str, ...]:
        """Return every rule's messages for one series."""
        return tuple(f for rule in self.rules for f in rule.faults(view, series))


@final
@dataclass(frozen=True, slots=True)
class Ragged:
    """A series has as many x values as y values."""

    def faults(self, view: PlotView, series: PlotSeries) -> tuple[str, ...]:
        """Return a message when ``x`` and ``y`` differ in length."""
        del view  # raggedness is a property of the series alone
        if series.is_ragged:
            return (f"x has {len(series.x)} points, y has {len(series.y)}",)
        return ()


@final
@dataclass(frozen=True, slots=True)
class XAxisData:
    """A series' x values satisfy the x axis."""

    def faults(self, view: PlotView, series: PlotSeries) -> tuple[str, ...]:
        """Return the x axis's messages about the series' x values."""
        return tuple(f"x {f}" for f in view.x_axis.data_faults(series.x))


@final
@dataclass(frozen=True, slots=True)
class YAxisData:
    """A series' y values satisfy the y axis."""

    def faults(self, view: PlotView, series: PlotSeries) -> tuple[str, ...]:
        """Return the y axis's messages about the series' y values."""
        return tuple(f"y {f}" for f in view.y_axis.data_faults(series.y))


@final
@dataclass(frozen=True, slots=True)
class BarCategories:
    """Bars are named on the x axis; the y axis of a bar chart has no categories."""

    def faults(self, view: PlotView, series: PlotSeries) -> tuple[str, ...]:
        """Return a message when a bar series sits on a categorical y axis."""
        if view.y_axis.categories and series.series_type == "bar":
            msg = (
                "y_axis.categories is not supported on a bar chart;"
                " name the bars with x_axis.categories"
            )
            return (msg,)
        return ()
