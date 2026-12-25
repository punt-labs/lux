"""When the Display may dial luxd-pty again, and what each failure says in the log."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from pathlib import Path
from typing import Self

from punt_lux.kernel.first_report import FirstReport
from punt_lux.kernel.peer_text import PeerText
from punt_lux.terminal.connection import TerminalConnection

logger = logging.getLogger(__name__)

RECONNECT_S = 1.0
REFUSAL_RETRY_S = 30.0
IDLE_LIMIT_S = 30.0  # the longest wait while no terminal needs the daemon
LOG_LIMIT = 300  # the longest daemon text written to one log line


class RedialPolicy:
    """Redial soon while a terminal waits, and back off while none does.

    With no terminal waiting the delay doubles from one second to thirty, and a
    refused hello waits thirty: a version disagreement is not fixed by asking
    again. Either wait ends as soon as the daemon's socket node appears or is
    replaced.
    """

    _path_of: Callable[[], Path]
    _first: FirstReport
    _retry_at: float
    _node: tuple[int, int, int] | None  # socket node last dialled; none if absent
    _is_watching: bool  # a new node ends the wait
    _idle_delay: float

    def __new__(cls, path_of: Callable[[], Path]) -> Self:
        self = super().__new__(cls)
        self._path_of = path_of
        self._first = FirstReport(logger)
        self._retry_at = 0.0
        self._node, self._is_watching = None, False
        self._idle_delay = RECONNECT_S
        return self

    @property
    def path(self) -> Path:
        return self._path_of()

    def seconds_until_due(self) -> float:
        """Return how long until a dial is allowed; zero when one is due now."""
        return max(0.0, self._retry_at - time.monotonic())

    def dial(self) -> TerminalConnection | None:
        """Connect to the daemon, or return none while a redial is not due."""
        node = self._node_now()
        is_new_node = self._is_watching and node is not None and node != self._node
        if time.monotonic() < self._retry_at and not is_new_node:
            return None
        self._node, self._is_watching = node, False
        return TerminalConnection(self.path)

    def failed(self, message: str, *, is_refusal: bool, is_idle: bool) -> None:
        """Log ``message`` once per distinct text and set the redial time."""
        shown = PeerText(message).line(LOG_LIMIT)
        if is_refusal:
            self._first.report(shown, "terminal daemon refused the hello: %s", shown)
            delay = REFUSAL_RETRY_S
        else:
            self._first.report(shown, "terminal daemon connection: %s", shown)
            delay = self._idle_delay if is_idle else RECONNECT_S
        if is_idle:
            self._idle_delay = min(IDLE_LIMIT_S, self._idle_delay * 2)
        self._is_watching = is_refusal or is_idle
        self._retry_at = time.monotonic() + delay

    def hurry(self) -> None:
        """Dial at once and forget the backoff, because a terminal is waiting."""
        self._retry_at, self._idle_delay = 0.0, RECONNECT_S
        self._is_watching = False

    def connected(self) -> None:
        """Forget past failures so the next one is reported and retried afresh."""
        self._first.forget()
        self._idle_delay = RECONNECT_S

    def _node_now(self) -> tuple[int, int, int] | None:
        try:
            info = self.path.stat()
        except FileNotFoundError:
            return None
        # The modification time tells a new socket from the old one when the
        # filesystem hands the new node a just-freed inode.
        return info.st_dev, info.st_ino, info.st_mtime_ns
