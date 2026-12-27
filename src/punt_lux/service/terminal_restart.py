"""Restart the terminal daemon, keeping its programs when it can hand them over."""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING, Self, final

from punt_lux.kernel.home_paths import LuxHome
from punt_lux.service.handover_files import HandoverOutcome
from punt_lux.service.inside_terminal import InsideTerminal
from punt_lux.service.running_daemon import RunningDaemon

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


@final
class TerminalRestart:
    """Choose between a hand-over and the supervisor's restart, and say which."""

    _socket: Path
    _supervised: Callable[[], str]

    def __new__(cls, supervised: Callable[[], str]) -> Self:
        """``supervised`` restarts the daemon the way its supervisor does."""
        self = super().__new__(cls)
        self._socket = LuxHome.display_pty_socket()
        self._supervised = supervised
        return self

    def run(self, *, end_programs: bool = False) -> str:
        """Restart the daemon and say what happened to the terminals.

        Raises:
            RuntimeError: The hand-over was refused or lost, or this shell
                would be ended by the restart.
        """
        daemon = RunningDaemon(self._socket)
        if daemon.takes_signal and not end_programs:
            return daemon.hand_over().summary()
        if not daemon.pid:
            return self._supervised()
        InsideTerminal.require_outside(self._socket)
        return self._end(daemon)

    def _end(self, daemon: RunningDaemon) -> str:
        """Restart through the supervisor and say how many terminals that ended."""
        # An unwritable outcome costs the names, never the restart asked for.
        with contextlib.suppress(OSError):
            HandoverOutcome.begin()
        count = daemon.program_count()
        restarted = self._supervised()
        outcome = HandoverOutcome.read()
        names = outcome.terminals if outcome.result == "ended" else ()
        count = len(names) or count
        noun = "terminal" if count == 1 else "terminals"
        which = f": {', '.join(names)}" if names else ""
        return f"Ended {count} {noun}{which}.\n{restarted}"
