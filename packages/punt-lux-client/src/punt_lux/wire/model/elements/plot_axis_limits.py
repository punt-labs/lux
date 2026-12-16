"""Limit strategies — how an axis turns the extent of its data into ``(min, max)``."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, final

__all__ = ["CategoricalLimits", "Limits", "PaddedLimits", "ZeroAnchoredLimits"]


class Limits(Protocol):
    """One way of fitting an axis to data spanning ``lo`` to ``hi``."""

    def span(self, lo: float, hi: float) -> tuple[float, float]:
        """Return the ``(min, max)`` the axis shows for that data."""
        ...


@final
@dataclass(frozen=True, slots=True)
class CategoricalLimits:
    """Fixed to the category slots ``0..count-1``, half a slot clear on each side."""

    count: int

    def span(self, lo: float, hi: float) -> tuple[float, float]:
        """Return the slot range; the data extent does not matter."""
        del lo, hi
        return (-0.5, self.count - 0.5)


@final
@dataclass(frozen=True, slots=True)
class PaddedLimits:
    """The data extent with ``padding`` times its range left clear on each side."""

    padding: float

    def span(self, lo: float, hi: float) -> tuple[float, float]:
        """Return the padded extent; a flat extent pads in proportion to its value."""
        pad = self.margin(lo, hi)
        return (lo - pad, hi + pad)

    def margin(self, lo: float, hi: float) -> float:
        """Return the clear space left on one side of data spanning ``lo``..``hi``.

        A flat extent has no range to take a fraction of, so it uses the value's
        own magnitude, at least 1: a large value still gets a margin wider than
        the spacing between floats, which a fixed margin would lose.
        """
        return (hi - lo if hi > lo else max(1.0, abs(lo))) * self.padding


@final
@dataclass(frozen=True, slots=True)
class ZeroAnchoredLimits:
    """Padded limits that leave no gap on the side where the data ends at zero.

    The value axis of a bar chart uses this so bars rest on the baseline.
    """

    padding: float

    def span(self, lo: float, hi: float) -> tuple[float, float]:
        """Return the padded extent with a zero edge kept exactly at zero."""
        low, high = PaddedLimits(self.padding).span(lo, hi)
        if lo == 0.0:
            return (0.0, high)
        return (low, 0.0) if hi == 0.0 else (low, high)
