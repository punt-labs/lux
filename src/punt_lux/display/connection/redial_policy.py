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
LOG_LIMIT = 300  # the longest daemon text written to one log line


class RedialPolicy:
    """Redial a dropped daemon soon; one that refused the hello, only if it changes.

    A refusal is a version disagreement: redialling every second cannot fix it,
    so the daemon is left alone until its socket node is replaced or a longer
    delay passes.
    """

    _path_of: Callable[[], Path]
    _first: FirstReport
    _retry_at: float
    _node: tuple[int, int, int] | None  # socket node at the refusal; none if absent
    _refusing: bool

    def __new__(cls, path_of: Callable[[], Path]) -> Self:
        self = super().__new__(cls)
        self._path_of = path_of
        self._first = FirstReport(logger)
        self._retry_at = 0.0
        self._node, self._refusing = None, False
        return self

    @property
    def path(self) -> Path:
        return self._path_of()

    def seconds_until_due(self) -> float:
        """Return how long until a dial is allowed; zero when one is due now."""
        return max(0.0, self._retry_at - time.monotonic())

    def dial(self) -> TerminalConnection | None:
        """Connect to the daemon, or return none while a redial is not due."""
        replaced = self._refusing and self._node_now() != self._node
        if time.monotonic() < self._retry_at and not replaced:
            return None
        self._refusing = False
        return TerminalConnection(self.path)

    def failed(self, message: str, *, is_refusal: bool) -> None:
        """Log ``message`` once per distinct text and set the redial time.

        A refused hello holds off redialling; any other failure schedules a
        quick redial.
        """
        shown = PeerText(message).line(LOG_LIMIT)
        if is_refusal:
            self._first.report(shown, "terminal daemon refused the hello: %s", shown)
            self._node, self._refusing = self._node_now(), True
            self._retry_at = time.monotonic() + REFUSAL_RETRY_S
        else:
            self._first.report(shown, "terminal daemon connection: %s", shown)
            self._retry_at = time.monotonic() + RECONNECT_S

    def connected(self) -> None:
        """Forget past failures so the next one is reported afresh."""
        self._first.forget()

    def _node_now(self) -> tuple[int, int, int] | None:
        try:
            info = self.path.stat()
        except FileNotFoundError:
            return None
        # The modification time tells a new socket from the old one when the
        # filesystem hands the new node a just-freed inode.
        return info.st_dev, info.st_ino, info.st_mtime_ns
