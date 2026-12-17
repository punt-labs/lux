"""RootProcesses — the live processes of a stack root that has no state file."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Self, final

from tools.demo_stack.errors import StackError
from tools.demo_stack.process import StackProcess

PROC = Path("/proc")
XVFB = "Xvfb"


@final
class RootProcesses:
    """Find a stack's processes by what the stack gave them, not by a record.

    A stack started before states were kept in the root has only its private
    directory to go by. The Hub and Display carry ``HOME=<root>/home`` or
    ``XDG_RUNTIME_DIR=<root>/run`` in their environment, and Xvfb runs with the
    root as its working directory. Matching on those, for this user's processes
    only, never catches a shell or editor that merely mentions the path.
    """

    _root: Path
    _uid: int
    __slots__ = ("_root", "_uid")

    def __new__(cls, root: Path, uid: int | None = None) -> Self:
        self = super().__new__(cls)
        self._root = root.resolve()
        self._uid = os.getuid() if uid is None else uid
        return self

    def find(self) -> list[StackProcess]:
        """Return the running processes that belong to the root, never this one."""
        found: list[StackProcess] = []
        for entry in sorted(PROC.iterdir(), key=lambda e: e.name):
            if not entry.name.isdigit() or int(entry.name) == os.getpid():
                continue
            try:
                if self._belongs(entry):
                    process = StackProcess.of(int(entry.name))
                    if not process.is_gone():
                        found.append(process)
            except (OSError, StackError):
                continue  # exited, or not ours to read, while we looked
        return found

    def _belongs(self, entry: Path) -> bool:
        if entry.stat().st_uid != self._uid:
            return False
        markers = {f"HOME={self._root}/home", f"XDG_RUNTIME_DIR={self._root}/run"}
        environ = (entry / "environ").read_bytes().split(b"\0")
        if markers & {item.decode(errors="replace") for item in environ}:
            return True
        return self._is_xvfb_here(entry)

    def _is_xvfb_here(self, entry: Path) -> bool:
        argv0 = (
            (entry / "cmdline").read_bytes().split(b"\0")[0].decode(errors="replace")
        )
        return Path(argv0).name == XVFB and (entry / "cwd").readlink() == self._root
