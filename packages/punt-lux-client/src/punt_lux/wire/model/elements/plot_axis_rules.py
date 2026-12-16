"""Axis rules — one check, one message, for data plotted on a ``PlotAxis``."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol, final

if TYPE_CHECKING:
    from punt_lux.wire.model.elements.plot_axis import PlotAxis

__all__ = [
    "AxisRule",
    "AxisRules",
    "CategoryCount",
    "CategorySlots",
    "WholeNumbers",
]


class AxisRule(Protocol):
    """One check of the values plotted on an axis against that axis's settings."""

    def faults(self, axis: PlotAxis, values: tuple[float, ...]) -> tuple[str, ...]:
        """Return this rule's messages for ``values``; empty when they pass."""
        ...


@final
@dataclass(frozen=True, slots=True)
class AxisRules:
    """The ordered rules every axis applies to the data plotted on it."""

    rules: tuple[AxisRule, ...] = field(
        default_factory=lambda: (CategoryCount(), CategorySlots(), WholeNumbers())
    )

    def faults(self, axis: PlotAxis, values: tuple[float, ...]) -> tuple[str, ...]:
        """Return every rule's messages for ``values``, in rule order."""
        return tuple(f for rule in self.rules for f in rule.faults(axis, values))


@final
@dataclass(frozen=True, slots=True)
class CategoryCount:
    """A category axis names at least as many slots as the series has points."""

    def faults(self, axis: PlotAxis, values: tuple[float, ...]) -> tuple[str, ...]:
        """Return a message when ``values`` outnumber the axis's categories."""
        count = len(axis.categories)
        if axis.categories and len(values) > count:
            return (f"has {len(values)} points but the axis names {count} categories",)
        return ()


@final
@dataclass(frozen=True, slots=True)
class CategorySlots:
    """On a category axis every value is a whole slot index in ``0..n-1``."""

    def faults(self, axis: PlotAxis, values: tuple[float, ...]) -> tuple[str, ...]:
        """Return a message when a value is not a slot index."""
        count = len(axis.categories)
        if axis.categories and any(v != int(v) or not 0 <= v < count for v in values):
            return (f"values must be slot indices 0..{count - 1}",)
        return ()


@final
@dataclass(frozen=True, slots=True)
class WholeNumbers:
    """An ``integer_ticks`` axis plots whole numbers only."""

    def faults(self, axis: PlotAxis, values: tuple[float, ...]) -> tuple[str, ...]:
        """Return a message when ``integer_ticks`` meets a fractional value."""
        if (
            axis.integer_ticks
            and not axis.categories
            and any(v != int(v) for v in values)
        ):
            return ("integer_ticks needs whole-number values",)
        return ()
