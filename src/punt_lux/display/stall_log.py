"""StallLog -- say, once painting resumes, where the time of a stall went."""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.display.thread_usage import (
    ProcessUsage,
    ThreadUsage,
    ThreadUsageReader,
    UsageReading,
)

if TYPE_CHECKING:
    from collections.abc import Callable

__all__ = ["StallLog"]

logger = logging.getLogger(__name__)


@final
class StallLog:
    """Watch the gap between buffer swaps and log one line for each long one.

    Call ``swapped`` on the thread that swaps: the line gives that thread's
    figures and, apart from them, the whole process's, since another thread
    can hold it up.
    A stall is explained by the change in the counters across it, so a recent
    reading is kept from before; reading at every swap would cost every frame.
    The line therefore names the span its figures cover, which starts at that
    reading and so a little before the gap.
    """

    # The idle rate is 30 frames a second, so a gap this long is never pacing.
    STALL_S: ClassVar[float] = 2.0
    REFRESH_S: ClassVar[float] = 1.0

    _clock: Callable[[], float]
    _read_usage: Callable[[], UsageReading]
    _last_swap: float
    _read_at: float
    _reading: UsageReading
    __slots__ = ("_clock", "_last_swap", "_read_at", "_read_usage", "_reading")

    def __new__(
        cls, *, clock: Callable[[], float], read_usage: Callable[[], UsageReading]
    ) -> Self:
        self = super().__new__(cls)
        self._clock = clock
        self._read_usage = read_usage
        # Negative: no swap has happened, so the first one ends no gap. The
        # reading is replaced there, on the swapping thread.
        self._last_swap = -1.0
        self._read_at = -1.0
        self._reading = UsageReading(ThreadUsage(0.0, None, None), ProcessUsage(0.0, 0))
        return self

    @classmethod
    def standard(cls) -> Self:
        """Build the log on the platform's clock and thread counters."""
        thread = ThreadUsageReader.standard()
        return cls(
            clock=time.perf_counter,
            read_usage=lambda: UsageReading(thread.read(), ProcessUsage.read()),
        )

    def swapped(self) -> None:
        """Note that a buffer swap just completed."""
        now = self._clock()
        last, self._last_swap = self._last_swap, now
        if last >= 0 and now - last > self.STALL_S:
            self._report(now, now - last)
        elif last < 0 or now - self._read_at >= self.REFRESH_S:
            self._read_at, self._reading = now, self._read_usage()

    def _report(self, now: float, gap_s: float) -> None:
        reading = self._read_usage()
        span_s = now - self._read_at
        used = reading.since(self._reading)
        logger.info(
            "paint stall: no buffer swap for %.1f s; "
            "render thread over the last %.1f s: %s; "
            "whole process, this thread included, over the same span: %s",
            gap_s,
            span_s,
            used.thread.describe(span_s),
            used.process.describe(),
        )
        self._read_at, self._reading = now, reading
