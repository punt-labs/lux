"""Tick strategies — where an axis places whole-number ticks inside a range."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import final

__all__ = ["WholeNumberTicks"]


@final
@dataclass(frozen=True, slots=True)
class WholeNumberTicks:
    """Whole multiples of a round step, at most about ``limit`` of them."""

    limit: int

    def values(self, lo: float, hi: float) -> tuple[float, ...]:
        """Return the tick positions inside ``lo``..``hi``.

        The step is 1, 2 or 5 times a power of ten, so a range reads 0, 100, 200
        rather than -20, 37, 94. A range that holds no whole number has no ticks,
        and neither does one whose span is not a finite number.
        """
        if not math.isfinite(hi - lo):
            return ()
        step = max(1, self._round_step((hi - lo) / self.limit))
        first = math.ceil(lo / step)
        last = math.floor(hi / step)
        return tuple(float(k * step) for k in range(first, last + 1))

    @staticmethod
    def _round_step(raw: float) -> int:
        """Return the smallest 1, 2 or 5 times a power of ten that is >= ``raw``."""
        if raw <= 1:
            return 1
        magnitude = int(10 ** math.floor(math.log10(raw)))
        return next(m * magnitude for m in (1, 2, 5, 10) if m * magnitude >= raw)
