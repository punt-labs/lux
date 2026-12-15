"""PlotAxis — how one plot axis is padded, ticked and labelled by category.

An axis is a small value class composed into ``PlotElement`` (once for x, once
for y), not extra flat fields: it owns the limit and tick arithmetic so the
renderer only forwards the answers to ImPlot. The wire form is the mapping
``{"categories": [...], "integer_ticks": true, "padding": 0.05}``; every key is
optional and an absent key takes its default.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import cast, final

__all__ = ["PlotAxis"]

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

    @property
    def has_explicit_ticks(self) -> bool:
        """Return whether this axis replaces ImPlot's automatic ticks."""
        return self.integer_ticks or bool(self.categories)

    def limits(self, lo: float, hi: float) -> tuple[float, float]:
        """Return the padded ``(min, max)`` for data spanning ``lo`` to ``hi``."""
        if self.categories:
            return (-0.5, len(self.categories) - 0.5)
        span = hi - lo if hi > lo else 1.0
        pad = span * self.padding
        return (lo - pad, hi + pad)

    def tick_values(self, lo: float, hi: float) -> tuple[float, ...]:
        """Return explicit tick positions inside ``lo``..``hi``.

        Category ticks sit on the slot indices; integer ticks are whole numbers,
        thinned to a stride so a wide range does not crowd the axis.
        """
        if self.categories:
            return tuple(float(i) for i in range(len(self.categories)))
        first = math.ceil(lo)
        last = math.floor(hi)
        step = max(1, math.ceil((last - first) / _MAX_INTEGER_TICKS))
        return tuple(float(v) for v in range(first, last + 1, step))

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
        if not isinstance(raw, Mapping):
            msg = f"{where} must be a mapping; got {type(raw).__name__}"
            raise ValueError(msg)
        axis = cast("Mapping[str, object]", raw)
        return cls(
            categories=cls._categories(
                axis.get("categories", []), f"{where}.categories"
            ),
            integer_ticks=cls._flag(
                axis.get("integer_ticks", False), f"{where}.integer_ticks"
            ),
            padding=cls._padding(
                axis.get("padding", _DEFAULT_PADDING), f"{where}.padding"
            ),
        )

    @staticmethod
    def _categories(value: object, where: str) -> tuple[str, ...]:
        """Return ``value`` as a tuple of category names or raise."""
        if not isinstance(value, list):
            msg = f"{where} must be a list of strings; got {type(value).__name__}"
            raise ValueError(msg)
        names = cast("list[object]", value)
        for i, name in enumerate(names):
            if not isinstance(name, str):
                msg = f"{where}[{i}] must be a string; got {type(name).__name__}"
                raise ValueError(msg)
        return tuple(cast("list[str]", names))

    @staticmethod
    def _flag(value: object, where: str) -> bool:
        """Return ``value`` as a bool or raise."""
        if not isinstance(value, bool):
            msg = f"{where} must be a bool; got {type(value).__name__}"
            raise ValueError(msg)
        return value

    @staticmethod
    def _padding(value: object, where: str) -> float:
        """Return ``value`` as a non-negative number or raise."""
        if isinstance(value, bool) or not isinstance(value, int | float) or value < 0:
            msg = f"{where} must be a non-negative number; got {value!r}"
            raise ValueError(msg)
        return float(value)
