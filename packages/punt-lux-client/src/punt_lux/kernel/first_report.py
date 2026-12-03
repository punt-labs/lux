"""Log a condition at WARNING the first time it is seen and at DEBUG after that."""

from __future__ import annotations

import logging
from collections.abc import Hashable
from typing import Self

DEFAULT_LIMIT = 64


class FirstReport:
    """Keep a retrying failure from writing one warning per attempt.

    The set of remembered conditions is bounded, so a source that invents a new
    condition each time cannot grow memory or the log without limit. Past the
    limit each new condition logs at debug, after one summary warning.
    """

    _logger: logging.Logger
    _limit: int
    _seen: set[Hashable]
    _overflowed: bool

    def __new__(cls, logger: logging.Logger, limit: int = DEFAULT_LIMIT) -> Self:
        self = super().__new__(cls)
        self._logger = logger
        self._limit = limit
        self._seen = set()
        self._overflowed = False
        return self

    @property
    def remembered(self) -> int:
        """Return how many distinct conditions are remembered."""
        return len(self._seen)

    def report(self, condition: Hashable, message: str, *args: object) -> None:
        """Warn when ``condition`` is new; log a repeat at debug."""
        if condition in self._seen:
            self._logger.debug(message, *args)
        elif len(self._seen) < self._limit:
            self._seen.add(condition)
            self._logger.warning(message, *args)
        else:
            if not self._overflowed:
                self._overflowed = True
                self._logger.warning(
                    "more than %d distinct conditions; further ones go to debug",
                    self._limit,
                )
            self._logger.debug(message, *args)

    def forget(self) -> None:
        """Warn again about every condition, as after the failure cleared."""
        self._seen.clear()
        self._overflowed = False
