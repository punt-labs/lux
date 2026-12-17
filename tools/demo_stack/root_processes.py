"""RootProcesses — the live processes of a stack root that has no state file."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Self, final

from tools.demo_stack.errors import StackError
from tools.demo_stack.process import StackProcess

PROC = Path("/proc")
# The programs a stack launches; anything else in the root is somebody's shell.
LAUNCHED = frozenset({"Xvfb", "luxd-hub", "luxd-display"})


@final
class RootProcesses:
    """Find a stack's processes by what the stack gave them, not by a record.

    A stack started before states were kept in the root has only its private
    directory to go by. Every child of a stack runs with the root as its working
    directory; the Hub and Display also rewrite their process title, which wipes
    ``HOME`` from ``environ``. A process counts when it is this user's and either
    carries ``HOME=<root>/home`` or ``XDG_RUNTIME_DIR=<root>/run``, or runs from
    the root as one of the programs a stack launches (Xvfb, luxd-hub,
    luxd-display). A shell or editor that merely sits in the root, or names it in
    its command line, is left alone, and so are this process and its ancestors.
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
        spared = self._self_and_ancestors()
        for entry in sorted(PROC.iterdir(), key=lambda e: e.name):
            if not entry.name.isdigit() or int(entry.name) in spared:
                continue
            try:
                if self._belongs(entry):
                    process = StackProcess.of(int(entry.name))
                    if not process.is_gone():
                        found.append(process)
            except (OSError, StackError):
                continue  # exited, or not ours to read, while we looked
        return found

    @staticmethod
    def _self_and_ancestors() -> set[int]:
        """Return this process's pid and every ancestor's, up to init."""
        chain: set[int] = set()
        pid = os.getpid()
        while pid > 1 and pid not in chain:
            chain.add(pid)
            try:
                stat = (PROC / str(pid) / "stat").read_text()
            except OSError:
                break
            pid = int(stat.rsplit(")", 1)[1].split()[1])  # field 4: the parent pid
        return chain

    def _belongs(self, entry: Path) -> bool:
        if entry.stat().st_uid != self._uid:
            return False
        if self._carries_root_in_environ(entry):
            return True
        return (entry / "cwd").readlink() == self._root and self._is_launched(entry)

    def _carries_root_in_environ(self, entry: Path) -> bool:
        markers = {f"HOME={self._root}/home", f"XDG_RUNTIME_DIR={self._root}/run"}
        environ = (entry / "environ").read_bytes().split(b"\0")
        return bool(markers & {item.decode(errors="replace") for item in environ})

    @staticmethod
    def _is_launched(entry: Path) -> bool:
        """Say whether the process is one of the programs a stack launches.

        The Hub and Display may run under Python and rewrite their title, so the
        executable, the kernel's name for the process, and the program named by
        the command line all count; the command line's other arguments do not.
        """
        argv = (entry / "cmdline").read_bytes().split(b"\0")
        names = {
            (entry / "exe").readlink().name,
            (entry / "comm").read_text().strip(),
            Path(argv[0].decode(errors="replace")).name,
        }
        if len(argv) > 1 and Path(argv[0].decode(errors="replace")).name.startswith(
            "python"
        ):
            names.add(Path(argv[1].decode(errors="replace")).name)
        return bool(names & LAUNCHED)
