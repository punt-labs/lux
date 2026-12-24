"""Pace one retry loop without retaining an unbounded failure count."""

from __future__ import annotations

from typing import Self, final


@final
class RetryDelay:
    """Double the interval after each failure up to a fixed ceiling."""

    _initial: float
    _maximum: float
    _next: float
    __slots__ = ("_initial", "_maximum", "_next")

    def __new__(cls, initial: float, maximum: float) -> Self:
        self = super().__new__(cls)
        self._initial = initial
        self._maximum = maximum
        self.reset()
        return self

    def advance(self) -> float:
        """Return this wait in seconds and prepare the next one."""
        delay = self._next
        self._next = min(delay * 2, self._maximum)
        return delay

    def reset(self) -> None:
        """Restart at the initial interval after recovery."""
        self._next = self._initial
