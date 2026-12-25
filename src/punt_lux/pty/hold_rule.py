"""Which endings keep a session's frame so the user can read what happened."""

from __future__ import annotations

import signal
from dataclasses import dataclass
from typing import ClassVar


@dataclass(frozen=True, slots=True)
class HoldRule:
    """Decide from the command, the status and the time alive.

    A program that never started, for a directory that could not be entered or
    a shell that could not be run, is always held, since nothing ran.
    Otherwise a shell (an empty command) is never held, nor is a program ended
    by Ctrl-C: killed by SIGINT, or status 130 from the shell that ran a
    pipeline.
    """

    command: str

    QUICK_S: ClassVar[float] = 5.0
    INTERRUPTED: ClassVar[frozenset[int]] = frozenset(
        {-signal.SIGINT, 128 + signal.SIGINT}
    )

    def holds(
        self, status: int, alive_s: float, *, never_started: bool = False
    ) -> bool:
        """Say whether a program that ended with ``status`` is held.

        ``status`` is negative for a death by signal.
        """
        if never_started:
            return True
        if not self.command or status in self.INTERRUPTED:
            return False
        return status != 0 or alive_s < self.QUICK_S

    def holds_hung_up(self) -> bool:
        """Say whether a program that outlived its terminal is held."""
        return bool(self.command)
