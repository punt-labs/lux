"""One stored pair of axis ranges in a scene's widget state."""

from __future__ import annotations

import math
from typing import Self, TypeGuard, cast, final

from punt_lux.display.replica.widget_state import WidgetState

__all__ = ["AxisRange", "RangeSlot"]

type AxisRange = tuple[float, float]
type _Slot = tuple[float, float, float, float]  # x_lo, x_hi, y_lo, y_hi

_SLOT_LENGTH = 4
_ABSENT_SLOT: _Slot = (math.nan, math.nan, math.nan, math.nan)  # nothing recorded


@final
class RangeSlot:
    """Read and write the ``x`` and ``y`` ranges kept under one widget-state key."""

    _state: WidgetState
    _key: str
    __slots__ = ("_key", "_state")

    def __new__(cls, state: WidgetState, key: str) -> Self:
        self = super().__new__(cls)
        self._state = state
        self._key = key
        return self

    @staticmethod
    def is_range(value: AxisRange) -> bool:
        """Return whether ``value`` is ``lo < hi`` with a span that is finite."""
        lo, hi = value
        return math.isfinite(hi - lo) and lo < hi

    def read(self, start: int, default: AxisRange) -> AxisRange:
        """Return the range at ``start`` (0 for x, 2 for y), or ``default``."""
        values = self._slot()
        pair = (values[start], values[start + 1])
        return pair if self.is_range(pair) else default

    def write(self, x: AxisRange, y: AxisRange) -> None:
        """Store ``x`` and ``y``; an invalid axis keeps its stored range, if any."""
        old = self._slot()
        merged = (*self._kept(x, old[:2]), *self._kept(y, old[2:]))
        if self.is_range(merged[:2]) or self.is_range(merged[2:]):
            self._state.set(self._key, merged)

    def _slot(self) -> _Slot:
        """Return the stored four floats, or all ``NaN`` when absent or corrupt."""
        stored = self._state.get(self._key)
        values: tuple[float, ...] = (
            cast("tuple[float, ...]", stored) if isinstance(stored, tuple) else ()
        )
        if not self._is_slot(values):
            return _ABSENT_SLOT
        return values

    @classmethod
    def _is_slot(cls, values: tuple[object, ...]) -> TypeGuard[_Slot]:
        """Return whether ``values`` is four real numbers, as ``write`` stores."""
        return len(values) == _SLOT_LENGTH and all(map(cls._is_number, values))

    @staticmethod
    def _is_number(value: object) -> bool:
        return isinstance(value, int | float) and not isinstance(value, bool)

    @classmethod
    def _kept(cls, new: AxisRange, old: AxisRange) -> AxisRange:
        return new if cls.is_range(new) else old
