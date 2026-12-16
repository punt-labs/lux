"""PlotAxis — how one plot axis is padded, ticked and labelled by category.

An axis is a small value class composed into ``PlotView`` (once for x, once for
y), not extra flat fields: it owns the limit and tick arithmetic so the renderer
only forwards the answers to ImPlot. The wire form is the closed mapping
``{"categories": [...], "integer_ticks": true, "padding": 0.05}``; every key is
optional, an absent key takes its default, and an unknown key is an error.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import final

from punt_lux.wire.model.elements.plot_axis_limits import (
    CategoricalLimits,
    PaddedLimits,
    ZeroAnchoredLimits,
)
from punt_lux.wire.model.elements.plot_axis_patch import AxisPatch
from punt_lux.wire.model.elements.plot_axis_rules import AxisRules

__all__ = ["PlotAxis"]

_DATA_RULES = AxisRules()

_MAX_INTEGER_TICKS = 8
_DEFAULT_PADDING = 0.05


@final
@dataclass(frozen=True, slots=True)
class PlotAxis:
    """Padding, whole-number ticks and category names for one plot axis.

    ``categories`` name the slots ``0..n-1`` (a bar chart's x axis) and fix the
    limits to those slots. ``integer_ticks`` keeps counts from showing ``2.5``.
    ``padding`` is the fraction of the data range left clear on each side, so a
    line never touches the frame.
    """

    categories: tuple[str, ...] = ()
    integer_ticks: bool = False
    padding: float = _DEFAULT_PADDING

    def is_pinned(self, *, is_static: bool) -> bool:
        """Return whether the viewer cannot move this axis.

        A static plot pins both axes. A category axis is pinned on any plot: its
        span is the declared slots, so a fit to the data would hide the unused
        ones.
        """
        return is_static or bool(self.categories)

    @property
    def has_explicit_ticks(self) -> bool:
        """Whether this axis replaces ImPlot's automatic ticks.

        Category ticks sit on the slot indices and integer ticks on whole numbers
        of the visible range; ImPlot's own locator would place fractional ones.
        """
        return bool(self.categories) or self.integer_ticks

    def data_faults(self, values: tuple[float, ...]) -> tuple[str, ...]:
        """Return why ``values`` plotted on this axis contradict its settings."""
        return _DATA_RULES.faults(self, values)

    def limits(
        self, lo: float, hi: float, *, anchored_at_zero: bool = False
    ) -> tuple[float, float]:
        """Return the padded ``(min, max)`` for data spanning ``lo`` to ``hi``.

        An axis anchored at zero (the value axis of a bar chart) takes no padding
        on the side where the data already ends at zero, so bars rest on the
        baseline instead of floating above a gap.
        """
        if self.categories:
            return CategoricalLimits(len(self.categories)).span(lo, hi)
        fit = ZeroAnchoredLimits if anchored_at_zero else PaddedLimits
        return fit(self.padding).span(lo, hi)

    def tick_values(self, lo: float, hi: float) -> tuple[float, ...]:
        """Return explicit tick positions inside ``lo``..``hi``.

        Category ticks sit on the slot indices. Integer ticks are whole multiples
        of a round step (1, 2 or 5 times a power of ten) so a range reads
        0, 100, 200 rather than -20, 37, 94. A range that holds no whole number
        has no ticks.
        """
        if self.categories:
            return tuple(float(i) for i in range(len(self.categories)))
        step = max(1, self._round_step((hi - lo) / _MAX_INTEGER_TICKS))
        first = math.ceil(lo / step)
        last = math.floor(hi / step)
        return tuple(float(k * step) for k in range(first, last + 1))

    def to_dict(self) -> dict[str, object]:
        """Return the JSON-compatible wire mapping."""
        return {
            "categories": list(self.categories),
            "integer_ticks": self.integer_ticks,
            "padding": self.padding,
        }

    @classmethod
    def from_wire(cls, raw: object, where: str) -> PlotAxis:
        """Decode a wire axis mapping, raising ``ValueError`` on a bad field."""
        return cls().patched(raw, where)

    def patched(self, raw: object, where: str) -> PlotAxis:
        """Return this axis with the keys of ``raw`` replaced and the rest kept."""
        return AxisPatch(where).apply(self, raw)

    @staticmethod
    def _round_step(raw: float) -> int:
        """Return the smallest 1, 2 or 5 times a power of ten that is >= ``raw``."""
        if raw <= 1:
            return 1
        magnitude = int(10 ** math.floor(math.log10(raw)))
        return next(m * magnitude for m in (1, 2, 5, 10) if m * magnitude >= raw)
