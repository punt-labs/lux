"""SaveRetry -- when a save that failed is to be tried again."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, ClassVar, Self, final

if TYPE_CHECKING:
    from collections.abc import Callable

__all__ = ["SaveRetry"]


@final
class SaveRetry:
    """Keep the wait after a failed save: doubling, up to a cap, until one works."""

    _FIRST_DELAY: ClassVar[float] = 1.0
    _LONGEST_DELAY: ClassVar[float] = 60.0

    _clock: Callable[[], float]
    _delay: float  # 0.0 while the last save succeeded
    _due: float  # infinite while no save is owed
    __slots__ = ("_clock", "_delay", "_due")

    def __new__(cls, clock: Callable[[], float]) -> Self:
        self = super().__new__(cls)
        self._clock = clock
        self._delay = 0.0
        self._due = math.inf
        return self

    @property
    def is_owed(self) -> bool:
        """Whether a save failed and none has worked since."""
        return self._due < math.inf

    @property
    def is_due(self) -> bool:
        """Whether a save is owed and its wait is over."""
        return self._clock() >= self._due

    def failed(self) -> bool:
        """Start the next wait; return whether this is the first failure in a row."""
        is_first = not self._delay
        self._delay = min(max(self._delay * 2, self._FIRST_DELAY), self._LONGEST_DELAY)
        self._due = self._clock() + self._delay
        return is_first

    def succeeded(self) -> bool:
        """Owe nothing more; return whether this save ended a run of failures."""
        had_failed = bool(self._delay)
        self._delay = 0.0
        self._due = math.inf
        return had_failed
