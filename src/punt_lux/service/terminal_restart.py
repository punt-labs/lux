"""Restart the terminal daemon, keeping its programs when it can hand them over."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.kernel.home_paths import LuxHome
from punt_lux.service.daemon_replacement import DaemonReplacement
from punt_lux.service.ended_programs import EndedPrograms
from punt_lux.service.inside_terminal import InsideTerminal
from punt_lux.service.running_daemon import RunningDaemon

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


@final
class TerminalRestart:
    """Choose between a hand-over and the supervisor's restart, and say which."""

    _NO_ANSWER: ClassVar[str] = (
        "The new terminal service did not answer within {:.0f} s. "
        "See ~/.punt-labs/lux/logs/lux.log."
    )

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
                does not answer or is not the supervisor's, this shell would be
                ended by the restart, or no new daemon answered after it.
        """
        daemon = RunningDaemon(self._socket)
        if daemon.takes_signal and not end_programs:
            return daemon.hand_over().summary()
        if daemon.pid:
            return self._end(daemon)
        if not self._is_active():
            return self._restart(0, str)
        return self._end_unanswering(end_programs=end_programs)

    def _end(self, daemon: RunningDaemon) -> str:
        """Restart through the supervisor and say how many terminals that ended."""
        if not self._is_active():
            raise RuntimeError(
                "Nothing was changed. Your programs are still running. Stopping "
                f"process {daemon.pid} ends them, and then this command can run. "
                "Your system did not start that process, so it cannot restart it."
            )
        InsideTerminal.require_outside(self._socket)
        ended = EndedPrograms.expecting(daemon.program_count())
        return self._restart(daemon.pid, lambda: ended.recorded().sentence)

    def _end_unanswering(self, *, end_programs: bool) -> str:
        """Restart a running daemon that does not answer, only when told to."""
        if not end_programs:
            raise RuntimeError(
                "The terminal service is running but its daemon does not answer, "
                "so a restart could end programs. Nothing was changed. "
                "'lux terminal restart --end-programs' restarts it anyway."
            )
        InsideTerminal.require_outside(self._socket)
        unknown = "how many terminals ended is not known."
        return self._restart(
            0,
            lambda: f"The daemon did not answer, so {unknown}",
            failed=f"The old terminal service gave no answer, so {unknown}",
        )

    def _restart(
        self, old_pid: int, ended: Callable[[], str], *, failed: str = ""
    ) -> str:
        """Restart, then succeed only once a new daemon answers.

        ``ended`` says what the stop ended and is read after it; ``failed``
        replaces that when no new daemon answers.
        """
        replacement = DaemonReplacement(self._socket, old_pid)
        restarted = self._supervised()
        said = ended()
        if not replacement.is_answering():
            no_answer = self._NO_ANSWER.format(replacement.WAIT_S)
            raise RuntimeError(" ".join(filter(None, (failed or said, no_answer))))
        return "\n".join(filter(None, (said, restarted)))
