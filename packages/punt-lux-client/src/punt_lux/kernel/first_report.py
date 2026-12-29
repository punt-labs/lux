"""Log a condition when new, again now and then, and at DEBUG between."""

from __future__ import annotations

import logging
import math
import time
from collections.abc import Callable, Hashable
from typing import Self

DEFAULT_LIMIT = 64
# Long enough to keep a retrying failure from filling the log, short enough that a
# reader of the last hour still finds it.
REMIND_AFTER_S = 600.0
# What recovers must hold this long before the failures before it are forgotten;
# a link that connects only to fail would otherwise warn at every attempt.
LASTED_S = 60.0


class FirstReport:
    """Keep a retrying condition from writing one line per attempt.

    It reports at WARNING unless told otherwise: an ending that is expected in
    normal use, but must still show in the log, is reported at INFO.

    A condition that persists is reported again every ``REMIND_AFTER_S``, so it never
    drops out of the log. The set of remembered conditions is bounded, so a source
    that invents a new condition each time cannot grow memory or the log without
    limit: past the limit new conditions log at debug, under one summary warning
    that repeats at the same interval. A condition not reported for that long
    gives up its place.
    """

    _logger: logging.Logger
    _limit: int
    _level: int
    _clock: Callable[[], float]
    _warned: dict[Hashable, float]  # condition -> when it last warned
    _seen: dict[Hashable, float]  # condition -> when it was last reported
    _overflow_warned: float
    # None: nothing has recovered since the last report.
    _recovered_at: float | None

    def __new__(
        cls,
        logger: logging.Logger,
        limit: int = DEFAULT_LIMIT,
        *,
        clock: Callable[[], float] = time.monotonic,
        level: int = logging.WARNING,
    ) -> Self:
        self = super().__new__(cls)
        self._logger = logger
        self._limit = limit
        self._level = level
        self._clock = clock
        self._warned = {}
        self._seen = {}
        self._overflow_warned = -math.inf
        self._recovered_at = None
        return self

    @property
    def remembered(self) -> int:
        """Return how many distinct conditions are remembered."""
        return len(self._warned)

    def report(self, condition: Hashable, message: str, *args: object) -> None:
        """Report ``condition`` when it is new or due again; otherwise log at debug."""
        now = self._clock()
        self._judge_recovery(now)
        if condition not in self._warned and len(self._warned) >= self._limit:
            self._release_quiet(now)
        if condition not in self._warned and len(self._warned) >= self._limit:
            self._report_overflow(now)
        else:
            self._seen[condition] = now
            if now - self._warned.get(condition, -math.inf) >= REMIND_AFTER_S:
                self._warned[condition] = now
                self._logger.log(self._level, message, *args)
                return
        self._logger.debug(message, *args)

    def recovered(self) -> None:
        """Note that what was failing works again.

        Every condition warns anew only if this holds for LASTED_S before
        the next report.
        """
        if self._recovered_at is None:
            self._recovered_at = self._clock()

    def _judge_recovery(self, now: float) -> None:
        since, self._recovered_at = self._recovered_at, None
        if since is not None and now - since >= LASTED_S:
            self._warned.clear()
            self._seen.clear()
            self._overflow_warned = -math.inf

    def _release_quiet(self, now: float) -> None:
        for condition, seen in list(self._seen.items()):
            if now - seen >= REMIND_AFTER_S:
                del self._seen[condition], self._warned[condition]

    def _report_overflow(self, now: float) -> None:
        if now - self._overflow_warned >= REMIND_AFTER_S:
            self._overflow_warned = now
            self._logger.log(
                self._level,
                "more than %d distinct conditions; further ones go to debug",
                self._limit,
            )
