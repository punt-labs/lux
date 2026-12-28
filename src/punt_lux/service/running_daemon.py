"""The terminal daemon serving the socket, as a restart command sees it."""

from __future__ import annotations

import fcntl
import os
import signal
import subprocess
import time
from pathlib import Path
from typing import ClassVar, Self, final

from punt_lux.kernel.socket_owner import SocketOwner
from punt_lux.service.ended_programs import EndedPrograms
from punt_lux.service.handover_files import HandoverOutcome, OwnerNote


@final
class RunningDaemon:
    """Signal it, wait for it and count what it holds, without its protocol."""

    # The rehearsal's own limit and a margin for the capture and adoption.
    WAIT_S: ClassVar[float] = 45.0
    STOP_S: ClassVar[float] = 10.0

    _socket: Path
    _pid: int  # 0 when nothing serves the socket
    _takes_signal: bool

    def __new__(cls, socket: Path) -> Self:
        self = super().__new__(cls)
        self._socket, self._pid = socket, SocketOwner(socket).pid() or 0
        # Only the process serving the socket is signalled: a note can be stale.
        self._takes_signal = self._pid != 0 and OwnerNote.read().pid == self._pid
        return self

    @property
    def pid(self) -> int:
        return self._pid

    @property
    def takes_signal(self) -> bool:
        """Whether it can be asked to hand over to new code."""
        return self._takes_signal

    def program_count(self) -> int:
        """Count the programs in its terminals: its children but for its helpers."""
        listed = subprocess.run(
            ["/bin/ps", "-A", "-o", "ppid=,args="],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.splitlines()
        # A helper shows its command until it has named itself.
        helpers = ("luxd-pty-menu", "punt_lux.pty.menu_entry", "--rehearse")
        return sum(
            1
            for line in listed
            if line.split(None, 1)[0] == str(self._pid)
            and not any(helper in line for helper in helpers)
        )

    def has_stopped(self) -> bool:
        """Wait a short while for it to stop serving the socket."""
        deadline = time.monotonic() + self.STOP_S
        while SocketOwner(self._socket).pid() == self._pid:
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.05)
        return True

    def hand_over(self) -> HandoverOutcome:
        """Ask it to take its new build and return what became of that.

        Raises:
            RuntimeError: Nothing was asked, or no outcome can come.
        """
        try:
            HandoverOutcome.begin()
        except OSError as error:
            raise RuntimeError(
                "Nothing was changed: the result of a restart cannot be written "
                f"to {HandoverOutcome.path()} ({error.strerror}). "
                "Your programs are still running."
            ) from error
        count = self.program_count()
        deadline = time.monotonic() + self.WAIT_S
        try:
            os.kill(self._pid, signal.SIGUSR2)
        except ProcessLookupError:
            raise self._stopped(count) from None
        while (outcome := HandoverOutcome.read()).result in ("pending", "ended"):
            if self._is_gone():
                raise self._stopped(count, HandoverOutcome.read().terminals)
            if time.monotonic() >= deadline:
                raise RuntimeError(
                    f"The terminal daemon did not answer within {self.WAIT_S:.0f} s. "
                    "Your programs are still running. "
                    "See ~/.punt-labs/lux/logs/lux.log."
                )
            time.sleep(0.05)
        return outcome

    def _is_gone(self) -> bool:
        """Whether it let go of its lock, which it holds through ``exec``."""
        try:
            with Path(f"{self._socket}.lock").open("rb") as lock:
                fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return OwnerNote.read().pid not in (0, self._pid)
        except FileNotFoundError:
            return True
        return True

    @staticmethod
    def _stopped(count: int, names: tuple[str, ...] = ()) -> RuntimeError:
        return RuntimeError(
            "The terminal daemon stopped during the hand-over, so its programs "
            f"ended ({EndedPrograms(count, names)}). "
            "See ~/.punt-labs/lux/logs/lux.log."
        )
