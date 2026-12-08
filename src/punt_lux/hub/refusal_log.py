"""Rate-limited WARNING log for the loopback guard's refusals."""

from __future__ import annotations

import logging
import time
from collections import OrderedDict
from typing import TYPE_CHECKING, ClassVar, Self, final

if TYPE_CHECKING:
    from collections.abc import Callable

__all__ = ["RefusalLog"]

logger = logging.getLogger("punt_lux.hub.loopback_guard")


@final
class _LineBudget:
    """Allow at most ``limit`` lines in each window of ``window`` seconds."""

    _limit: int
    _window: float
    _start: float
    _used: int
    __slots__ = ("_limit", "_start", "_used", "_window")

    def __new__(cls, limit: int, window: float) -> Self:
        """Start with an expired window, so the first line is always allowed."""
        self = super().__new__(cls)
        self._limit = limit
        self._window = window
        self._start = float("-inf")
        self._used = 0
        return self

    def spend(self, now: float) -> bool:
        """Take one line from the budget; return False when it is spent."""
        if now - self._start >= self._window:
            self._start = now
            self._used = 0
        if self._used >= self._limit:
            return False
        self._used += 1
        return True


@final
class RefusalLog:
    """Log refusals without letting the sender of the requests flood the log.

    Every value logged is chosen by whoever sent the request, so it is clipped,
    and two limits apply. One (reason, value) is logged at most once per window,
    and at most ``LINES_PER_WINDOW`` lines are written per window across all
    values, so a page that varies its Host or Origin cannot flood the log
    either. A refusal that is not logged is counted, and the next line written
    reports the count, so none is lost without trace. The table of recently
    logged values has a fixed size; the least recently seen entry is dropped
    first.
    """

    LINES_PER_WINDOW: ClassVar[int] = 20
    _CLIP: ClassVar[int] = 200
    _window: float
    _capacity: int
    _clock: Callable[[], float]
    _seen: OrderedDict[tuple[str, str], float]
    _budget: _LineBudget
    _unlogged: int
    __slots__ = ("_budget", "_capacity", "_clock", "_seen", "_unlogged", "_window")

    def __new__(
        cls,
        window: float = 60.0,
        capacity: int = 64,
        clock: Callable[[], float] = time.monotonic,
    ) -> Self:
        """Set the window in seconds, the table size and the time source."""
        self = super().__new__(cls)
        self._window = window
        self._capacity = capacity
        self._clock = clock
        self._seen = OrderedDict()
        self._budget = _LineBudget(cls.LINES_PER_WINDOW, window)
        self._unlogged = 0
        return self

    @property
    def tracked(self) -> int:
        """Return how many distinct refusals the table holds."""
        return len(self._seen)

    @classmethod
    def clip(cls, value: str) -> str:
        """Return ``value`` cut to a loggable length."""
        return value if len(value) <= cls._CLIP else value[: cls._CLIP] + "..."

    def refuse(self, reason: str, value: str, scope_type: str, path: str) -> None:
        """Record a refusal and write a line unless a limit withholds it.

        ``reason`` names what was wrong, such as ``"repeated Host"``.
        """
        key = (reason, self.clip(value))
        now = self._clock()
        if not self._fresh(key, now) or not self._budget.spend(now):
            self._unlogged += 1
            return
        self._remember(key, now)
        extra = (
            f" ({self._unlogged} earlier refusals not logged)" if self._unlogged else ""
        )
        self._unlogged = 0
        logger.warning(
            "refused %s %r: %s %r%s", scope_type, self.clip(path), reason, key[1], extra
        )

    def _fresh(self, key: tuple[str, str], now: float) -> bool:
        last = self._seen.get(key)
        return last is None or now - last >= self._window

    def _remember(self, key: tuple[str, str], now: float) -> None:
        self._seen.pop(key, None)
        self._seen[key] = now
        while len(self._seen) > self._capacity:
            self._seen.popitem(last=False)
