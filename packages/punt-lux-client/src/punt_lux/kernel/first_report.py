"""Log a condition at WARNING the first time it is seen and at DEBUG after that."""

from __future__ import annotations

import logging
from collections.abc import Hashable
from typing import Self


class FirstReport:
    """Keep a retrying failure from writing one warning per attempt."""

    _logger: logging.Logger
    _seen: set[Hashable]

    def __new__(cls, logger: logging.Logger) -> Self:
        self = super().__new__(cls)
        self._logger = logger
        self._seen = set()
        return self

    def report(self, condition: Hashable, message: str, *args: object) -> None:
        """Warn when ``condition`` is new; log a repeat at debug."""
        log = self._logger.debug if condition in self._seen else self._logger.warning
        self._seen.add(condition)
        log(message, *args)

    def forget(self) -> None:
        """Warn again about every condition, as after the failure cleared."""
        self._seen.clear()
