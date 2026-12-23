"""End a rig child's process group when the test run that started it is gone."""

from __future__ import annotations

import os
import signal
import sys
import time
from typing import Self, final

_POLL_S = 0.25


@final
class RigWatchdog:
    """Watch one child of a test run and kill its group if the run dies first.

    A killed run (a cancelled job, a timeout) runs no teardown, and a rig child
    has a session of its own, so without a watcher it outlives the run. Every
    platform can use this; Linux also asks the kernel (see ``ChildProcess``).
    """

    _run: int
    _child: int
    __slots__ = ("_child", "_run")

    def __new__(cls, run: int, child: int) -> Self:
        self = super().__new__(cls)
        self._run = run
        self._child = child
        return self

    def watch(self) -> None:
        """Return when the child has ended; kill its group when the run ends first."""
        while self._child_is_alive():
            if os.getppid() != self._run:
                os.killpg(self._child, signal.SIGKILL)
                return
            time.sleep(_POLL_S)

    def _child_is_alive(self) -> bool:
        try:
            os.kill(self._child, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        return True


if __name__ == "__main__":
    RigWatchdog(int(sys.argv[1]), int(sys.argv[2])).watch()
