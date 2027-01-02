"""When the Display may use a Hub's next terminal stream, and what failures say."""

from __future__ import annotations

import logging
import time
from typing import Self

from punt_lux.kernel.first_report import FirstReport
from punt_lux.kernel.peer_text import PeerText

logger = logging.getLogger(__name__)

RECONNECT_S = 1.0
REFUSAL_RETRY_S = 30.0
IDLE_LIMIT_S = 30.0  # the longest wait while no terminal needs the daemon
LOG_LIMIT = 300  # the longest daemon text written to one log line


class RedialPolicy:
    """Retry soon while a terminal waits, and back off while none does.

    With no terminal waiting the delay doubles from one second to thirty, and a
    refused hello waits thirty: a version disagreement is not fixed by asking
    again.
    """

    _first: FirstReport
    _retry_at: float
    _idle_delay: float

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._first = FirstReport(logger)
        self._retry_at = 0.0
        self._idle_delay = RECONNECT_S
        return self

    def seconds_until_due(self) -> float:
        """Return how long until a retry is allowed; zero when one is due now."""
        return max(0.0, self._retry_at - time.monotonic())

    def failed(self, message: str, *, is_refusal: bool, is_idle: bool) -> None:
        """Report ``message`` and set the retry time."""
        shown = PeerText(message).line(LOG_LIMIT)
        if is_refusal:
            self._first.report(shown, "terminal daemon refused the hello: %s", shown)
            delay = REFUSAL_RETRY_S
        else:
            self._first.report(shown, "terminal daemon connection: %s", shown)
            delay = self._idle_delay if is_idle else RECONNECT_S
        if is_idle:
            self._idle_delay = min(IDLE_LIMIT_S, self._idle_delay * 2)
        self._retry_at = time.monotonic() + delay

    def spare_lost(self, message: str) -> None:
        """Report why an unused stream ended; the next one is used without delay."""
        shown = PeerText(message).line(LOG_LIMIT)
        self._first.report(shown, "terminal connection: %s", shown)

    def hurry(self) -> None:
        """Retry at once and forget the backoff, because a terminal is waiting."""
        self._retry_at, self._idle_delay = 0.0, RECONNECT_S

    def connected(self) -> None:
        """Retry afresh; failures are news again once this connection has lasted."""
        self._first.recovered()
        self._idle_delay = RECONNECT_S
