"""Remove the terminal daemon's registration, and say what that ended."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.kernel.home_paths import LuxHome
from punt_lux.service.ended_programs import EndedPrograms
from punt_lux.service.running_daemon import RunningDaemon

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


@final
class TerminalRemoval:
    """Uninstall through the supervisor and report only what really stopped."""

    _socket: Path
    _supervised: Callable[[], str]
    _is_active: Callable[[], bool]

    def __new__(
        cls, supervised: Callable[[], str], is_active: Callable[[], bool]
    ) -> Self:
        """``supervised`` uninstalls; ``is_active`` asks the supervisor first."""
        self = super().__new__(cls)
        self._socket = LuxHome.resolve().pty_socket
        self._supervised, self._is_active = supervised, is_active
        return self

    def run(self) -> str:
        """Uninstall and say how many terminals that ended and which.

        Raises:
            RuntimeError: The supervisor's daemon is still serving afterwards.
        """
        daemon = RunningDaemon(self._socket)
        was_active = self._is_active()
        if not daemon.pid:
            said = (
                "The terminal service gave no answer, so how many terminals ended "
                "is not known."
                if was_active
                else EndedPrograms(0).sentence
            )
            return f"{said}\n{self._supervised()}"
        if not was_active:
            return (
                f"{self._supervised()}\n"
                f"Process {daemon.pid} is still running your terminals. No terminal "
                "was ended. Your system did not start that process, so it did not "
                "stop it."
            )
        return self._end(daemon)

    def _end(self, daemon: RunningDaemon) -> str:
        ended = EndedPrograms.expecting(daemon.program_count())
        removed = self._supervised()
        if not daemon.has_stopped():
            raise RuntimeError(
                f"{removed}\nProcess {daemon.pid} is still running your terminals. "
                "No terminal was ended. See ~/.punt-labs/lux/logs/lux.log."
            )
        return f"{ended.recorded().sentence}\n{removed}"
