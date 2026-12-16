"""PlotBounds — the extent of plotted data along one axis."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from collections.abc import Iterable

    from punt_lux.wire.model.elements.plot_series import PlotSeries

__all__ = ["PlotBounds"]


@final
@dataclass(frozen=True, slots=True)
class PlotBounds:
    """A closed range ``lo`` to ``hi`` of data values on one axis."""

    lo: float
    hi: float

    @classmethod
    def spanning(cls, extents: Iterable[PlotBounds]) -> Self:
        """Return the smallest range covering every extent; ``0..1`` when none."""
        parts = list(extents)
        if not parts:
            return cls(0.0, 1.0)
        return cls(min(p.lo for p in parts), max(p.hi for p in parts))

    @classmethod
    def of_x(cls, series: Iterable[PlotSeries]) -> Self:
        """Return the x extent of every plottable series; ``0..1`` when none."""
        return cls.spanning(s.x_bounds for s in series if s.is_plottable)

    @classmethod
    def of_y(cls, series: Iterable[PlotSeries]) -> Self:
        """Return the y extent of every plottable series; ``0..1`` when none."""
        return cls.spanning(s.y_bounds for s in series if s.is_plottable)

    def including(self, value: float) -> Self:
        """Return this range stretched, if needed, to contain ``value``."""
        return type(self)(min(self.lo, value), max(self.hi, value))

    def widened(self, by: float) -> Self:
        """Return this range grown by ``by`` on each side."""
        return type(self)(self.lo - by, self.hi + by)
