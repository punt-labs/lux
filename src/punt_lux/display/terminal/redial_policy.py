"""When the Display may dial luxd-pty again, and what each failure says in the log."""

from __future__ import annotations

import logging
import time
from collections.abc import Iterable
from pathlib import Path
from typing import Self

from punt_lux.display.terminal.hello_refused_error import HelloRefusedError
from punt_lux.display.terminal.remote import RemoteSession
from punt_lux.display.terminal.remote_phase import RemotePhase
from punt_lux.kernel.first_report import FirstReport
from punt_lux.terminal.connection import TerminalConnection
from punt_lux.terminal.hello_versions import HelloVersions

logger = logging.getLogger(__name__)

RECONNECT_S = 1.0
REFUSAL_RETRY_S = 30.0
REASON_LIMIT = 300  # the daemon's refusal names both version pairs


class RedialPolicy:
    """Redial a dropped daemon soon; one that refused the hello, only if it changes.

    A refusal is a version disagreement: redialling every second cannot fix it,
    so the refused sessions stay failed until the daemon's socket node is
    replaced or a longer delay passes.
    """

    _path: Path
    _first: FirstReport
    _retry_at: float
    _refused: tuple[RemoteSession, ...]  # sessions failed by the last refusal
    _node: tuple[int, int, int] | None  # socket node at the refusal; none if absent
    _refusing: bool

    def __new__(cls, path: Path) -> Self:
        self = super().__new__(cls)
        self._path = path
        self._first = FirstReport(logger)
        self._retry_at = 0.0
        self._refused, self._node, self._refusing = (), None, False
        return self

    def dial(self) -> TerminalConnection | None:
        """Connect to the daemon, or return none while a redial is not due.

        Lifting a refusal revives the sessions it failed.
        """
        replaced = self._refusing and self._node_now() != self._node
        if time.monotonic() < self._retry_at and not replaced:
            return None
        if self._refusing:
            self._refusing = False
            for session in self._refused:
                if session.phase is RemotePhase.FAILED:
                    session.disconnected("reconnecting to luxd-pty")
        return TerminalConnection(self._path)

    def failed(self, error: Exception, sessions: Iterable[RemoteSession]) -> str:
        """Log ``error``, set the redial time, and return the status to show.

        A refused hello fails the live sessions and holds off redialling; any
        other failure schedules a quick redial.
        """
        if isinstance(error, HelloRefusedError):
            reason = HelloVersions.clip(str(error), REASON_LIMIT)
            self._refuse(reason, sessions)
            return reason
        message = HelloVersions.clip(f"{self._path}: {error}", REASON_LIMIT)
        self._first.report(message, "terminal daemon connection: %s", message)
        self._retry_at = time.monotonic() + RECONNECT_S
        return message

    def _refuse(self, reason: str, sessions: Iterable[RemoteSession]) -> None:
        self._first.report(reason, "terminal daemon refused the hello: %s", reason)
        self._refused = tuple(
            s
            for s in sessions
            if s.phase not in (RemotePhase.FAILED, RemotePhase.CLOSED)
        )
        for session in self._refused:
            session.fail(reason)
        self._node, self._refusing = self._node_now(), True
        self._retry_at = time.monotonic() + REFUSAL_RETRY_S

    def connected(self) -> None:
        """Forget past failures so the next one is reported afresh."""
        self._first.forget()

    def _node_now(self) -> tuple[int, int, int] | None:
        try:
            info = self._path.stat()
        except FileNotFoundError:
            return None
        # The modification time tells a new socket from the old one when the
        # filesystem hands the new node a just-freed inode.
        return info.st_dev, info.st_ino, info.st_mtime_ns
