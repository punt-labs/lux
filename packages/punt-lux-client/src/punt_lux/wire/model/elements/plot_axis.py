"""PlotAxis — how one plot axis is padded, ticked and labelled by category.

An axis is a small value class composed into ``PlotView`` (once for x, once for
y), not extra flat fields: it owns the limit and tick arithmetic so the renderer
only forwards the answers to ImPlot. The wire form is the closed mapping
``{"categories": [...], "integer_ticks": true, "padding": 0.05}``; every key is
optional, an absent key takes its default, and an unknown key is an error.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import final

from punt_lux.wire.model.elements.plot_axis_limits import (
    CategoricalLimits,
    PaddedLimits,
    ZeroAnchoredLimits,
)
from punt_lux.wire.model.elements.plot_axis_patch import AxisPatch
from punt_lux.wire.model.elements.plot_axis_rules import AxisRules
from punt_lux.wire.model.elements.plot_padding import Padding
from punt_lux.wire.model.elements.plot_ticks import WholeNumberTicks

__all__ = ["PlotAxis"]

_DATA_RULES = AxisRules()

_WHOLE_NUMBERS = WholeNumberTicks(limit=8)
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

    def __post_init__(self) -> None:
        """Refuse a padding the wire would refuse; hold it with one zero."""
        # frozen: the one write of the decoded value, so -0.0 is held as 0.0
        object.__setattr__(
            self, "padding", Padding.from_wire(self.padding, "padding").value
        )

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

        Category ticks sit on the slot indices; integer ticks are the whole
        numbers ``WholeNumberTicks`` picks for the range.
        """
        if self.categories:
            return tuple(float(i) for i in range(len(self.categories)))
        return _WHOLE_NUMBERS.values(lo, hi)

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
