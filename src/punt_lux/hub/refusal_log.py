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
class RefusalLog:
    """Log each distinct refusal at most once per window, counting the rest.

    The logged value is chosen by whoever sent the request, so it is clipped,
    and a page that loops requests cannot flood the log: repeats of one
    (kind, value) inside the window are counted and reported by the next line
    that is written for it. The table of tracked refusals has a fixed size; the
    least recently seen entry is dropped first.
    """

    _CLIP: ClassVar[int] = 200
    _window: float
    _capacity: int
    _clock: Callable[[], float]
    _seen: OrderedDict[tuple[str, str], tuple[float, int]]
    __slots__ = ("_capacity", "_clock", "_seen", "_window")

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
        return self

    @property
    def tracked(self) -> int:
        """Return how many distinct refusals the table holds."""
        return len(self._seen)

    @classmethod
    def clip(cls, value: str) -> str:
        """Return ``value`` cut to a loggable length."""
        return value if len(value) <= cls._CLIP else value[: cls._CLIP] + "..."

    def refuse(self, kind: str, value: str, scope_type: str, path: str) -> None:
        """Record a refusal and write a line unless one was written recently."""
        key = (kind, self.clip(value))
        now = self._clock()
        last, suppressed = self._seen.pop(key, (None, 0))
        if last is not None and now - last < self._window:
            self._seen[key] = (last, suppressed + 1)
            return
        self._seen[key] = (now, 0)
        while len(self._seen) > self._capacity:
            self._seen.popitem(last=False)
        extra = f" ({suppressed} similar refusals suppressed)" if suppressed else ""
        logger.warning(
            "refused %s %s: non-loopback %s %r%s",
            scope_type,
            self.clip(path),
            kind,
            key[1],
            extra,
        )
