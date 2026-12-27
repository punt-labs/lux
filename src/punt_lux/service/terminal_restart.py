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
    _is_active: Callable[[], bool]

    def __new__(
        cls, supervised: Callable[[], str], is_active: Callable[[], bool]
    ) -> Self:
        """``supervised`` restarts the daemon the way its supervisor does.

        ``is_active`` asks that supervisor whether the daemon is running.
        """
        self = super().__new__(cls)
        # Where the supervisor starts the daemon; LUX_PTY_SOCKET names another.
        self._socket = LuxHome.resolve().pty_socket
        self._supervised, self._is_active = supervised, is_active
        return self

    def run(self, *, end_programs: bool = False) -> str:
        """Restart the daemon and say what happened to the terminals.

        Raises:
            RuntimeError: The hand-over was refused or lost, the running daemon
                does not answer, or this shell would be ended by the restart.
        """
        daemon = RunningDaemon(self._socket)
        if daemon.takes_signal and not end_programs:
            return daemon.hand_over().summary()
        if daemon.pid:
            InsideTerminal.require_outside(self._socket)
            return self._end(daemon)
        if not self._is_active():
            return self._supervised()
        return self._end_unanswering(end_programs=end_programs)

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

    def _end_unanswering(self, *, end_programs: bool) -> str:
        """Restart a running daemon that does not answer, only when told to."""
        if not end_programs:
            raise RuntimeError(
                "The terminal service is running but its daemon does not answer, "
                "so a restart could end programs. Nothing was changed. "
                "'lux terminal restart --end-programs' restarts it anyway."
            )
        InsideTerminal.require_outside(self._socket)
        return (
            "The daemon did not answer, so how many terminals ended is not known.\n"
            f"{self._supervised()}"
        )
