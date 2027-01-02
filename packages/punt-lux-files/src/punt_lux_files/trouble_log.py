"""Say one standing failure once, however often it recurs."""

from __future__ import annotations

import logging
from typing import Self, final

from punt_lux.kernel.logging_config import failure_details

__all__ = ["TroubleLog"]


@final
class TroubleLog:
    """Warn of one thing that keeps failing: once, until the reason changes.

    Work retried every few seconds would otherwise fill the shared log.
    """

    _logger: logging.Logger
    _what: str
    _said: str  # the reason last warned of; empty after success
    __slots__ = ("_logger", "_said", "_what")

    def __new__(cls, logger: logging.Logger, what: str) -> Self:
        """Warn on ``logger`` that ``what`` happened."""
        self = super().__new__(cls)
        self._logger, self._what, self._said = logger, what, ""
        return self

    def failed(self, error: Exception) -> None:
        """Note a failure; its message is not logged, as it may name a file."""
        self.note(failure_details(error))

    def note(self, reason: str) -> None:
        """Note how the work went: why it failed, or empty when it did not.

        ``reason`` is logged as it is, so it must name no file or folder.
        """
        if reason and reason != self._said:
            self._logger.warning("%s: %s", self._what, reason)
        self._said = reason

    def worked(self) -> None:
        """Note a success, so the next failure is news again."""
        self._said = ""
