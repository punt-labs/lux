"""How a window's time divides between fluid, below-target and idle frames."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from collections.abc import Iterable

__all__ = ["TimeShares"]


@final
@dataclass(frozen=True, slots=True)
class TimeShares:
    """Time-weighted shares: each frame counts for its duration, not as one frame.

    A 500 ms stall is one frame but half a second of stutter, so it weighs 500.
    Active shares are of active time; the idle share is of the whole window.
    ``has_active_time`` says whether the active shares mean anything: with no
    active time they are 0.0, which must not be read as "nothing was fluid".
    """

    has_active_time: bool
    fluid_active_pct: float
    below_active_pct: float
    idle_window_pct: float

    @classmethod
    def of(
        cls, active_ms: Iterable[float], idle_ms: Iterable[float], fluid_ms: float
    ) -> Self:
        """Weigh active and idle frame intervals against the fluid threshold."""
        active = list(active_ms)
        active_total = sum(active)
        fluid_total = sum(i for i in active if i <= fluid_ms)
        idle_total = sum(idle_ms)
        return cls(
            has_active_time=active_total > 0,
            fluid_active_pct=cls._pct(fluid_total, active_total),
            below_active_pct=cls._pct(active_total - fluid_total, active_total),
            idle_window_pct=cls._pct(idle_total, active_total + idle_total),
        )

    @staticmethod
    def _pct(part: float, whole: float) -> float:
        """Return ``part`` as a percentage of ``whole``; no time claims no share."""
        return part / whole * 100 if whole else 0.0
