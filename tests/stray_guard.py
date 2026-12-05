"""StrayGuard — the processes and threads a test run leaves running."""

from __future__ import annotations

import os
import subprocess
import threading
from typing import Self, final

__all__ = ["StrayGuard"]


@final
class StrayGuard:
    """Children of this process, and threads, that outlived the tests that made them.

    A child no test waited for is a zombie or a running process that can still
    write into the session's temp tree while it is removed; a thread that is
    still alive can do the same. Each test must end what it starts.
    """

    _pid: int
    __slots__ = ("_pid",)

    def __new__(cls, pid: int | None = None) -> Self:
        self = super().__new__(cls)
        self._pid = os.getpid() if pid is None else pid
        return self

    def children(self) -> tuple[str, ...]:
        """Return ``pid state command`` for each child process still present."""
        listing = subprocess.run(
            ["/bin/ps", "-A", "-o", "pid=,ppid=,stat=,command="],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        found: list[str] = []
        for line in listing.splitlines():
            pid, parent, state, *command = line.split(None, 3)
            if parent == str(self._pid) and not self._is_listing(command):
                found.append(f"{pid} {state} {''.join(command)[:100]}")
        return tuple(found)

    @staticmethod
    def _is_listing(command: list[str]) -> bool:
        """Whether ``command`` is the ``ps`` that is taking this very listing."""
        return bool(command) and command[0].startswith("/bin/ps ")

    @staticmethod
    def threads() -> tuple[str, ...]:
        """Return the names of the threads still alive besides the main one."""
        main = threading.main_thread()
        return tuple(t.name for t in threading.enumerate() if t is not main)

    def assert_clean(self) -> None:
        """Fail naming every child process and thread still present."""
        left = [*self.children(), *self.threads()]
        if left:
            raise AssertionError(
                f"{len(left)} process(es) or thread(s) outlived the test run: "
                + "; ".join(left)
            )
