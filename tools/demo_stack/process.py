"""StackProcess — one child the stack started, identified beyond its pid."""

from __future__ import annotations

import os
import signal
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Literal, Self, final

from tools.demo_stack.errors import StackError

GRACE_SECONDS = 5.0
_STATE, _PGRP, _START = 0, 2, 19  # indexes into the fields after "(comm)"

type Identity = Literal["same", "gone", "reused", "exe-changed"]


@final
class StackProcess:
    """A child's pid, start time and executable, which together name one process.

    A pid alone can be reused after the child exits. The start time (field 22
    of ``/proc/<pid>/stat``) and the executable change on reuse, so a stale
    state file can never make ``stop`` signal a stranger.
    """

    _pid: int
    _start: int
    _exe: str
    __slots__ = ("_exe", "_pid", "_start")

    def __new__(cls, pid: int, start: int, exe: str) -> Self:
        self = super().__new__(cls)
        self._pid = pid
        self._start = start
        self._exe = exe
        return self

    @classmethod
    def of(cls, pid: int) -> Self:
        """Describe the live process ``pid``; raise if it has already gone."""
        try:
            start = int(cls._fields(pid)[_START])
            exe = str(Path(f"/proc/{pid}/exe").readlink())
        except OSError as exc:
            msg = f"process {pid} is not running"
            raise StackError(msg) from exc
        return cls(pid, start, exe)

    @classmethod
    def from_json(cls, raw: Mapping[str, object]) -> Self:
        """Rebuild from ``to_json`` output."""
        return cls(int(str(raw["pid"])), int(str(raw["start"])), str(raw["exe"]))

    def to_json(self) -> dict[str, object]:
        """Return the JSON form stored in the state file."""
        return {"pid": self._pid, "start": self._start, "exe": self._exe}

    @property
    def pid(self) -> int:
        """Return the pid, which is also the process group id."""
        return self._pid

    def is_gone(self) -> bool:
        """Return whether the process has exited (a zombie counts as exited)."""
        try:
            return self._fields(self._pid)[_STATE] == "Z"
        except OSError:
            return True

    def identity(self) -> Identity:
        """Say whether the pid still names the process this stack started.

        The start time is unique per boot, so it alone decides reuse. The
        executable is a second check; a ``(deleted)`` suffix (the binary was
        upgraded while running) does not count as a change.
        """
        try:
            start = int(self._fields(self._pid)[_START])
            exe = str(Path(f"/proc/{self._pid}/exe").readlink())
        except OSError:
            return "gone"
        if start != self._start:
            return "reused"
        if self._bare(exe) != self._bare(self._exe):
            return "exe-changed"
        return "same"

    def is_running(self) -> bool:
        """Return whether the pid still names the process this stack started."""
        return self.identity() == "same" and not self.is_gone()

    def group_alive(self) -> bool:
        """Return whether any non-zombie process is still in this pid's group."""
        for entry in Path("/proc").iterdir():
            if not entry.name.isdigit():
                continue
            try:
                fields = self._fields(int(entry.name))
            except OSError:
                continue
            if int(fields[_PGRP]) == self._pid and fields[_STATE] != "Z":
                return True
        return False

    @staticmethod
    def _bare(exe: str) -> str:
        return exe.removesuffix(" (deleted)")

    def terminate(self) -> bool:
        """SIGTERM then SIGKILL the whole group; return whether it is all gone."""
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(self._pid, sig)
            except ProcessLookupError:
                return True
            except PermissionError:
                return False
            if self._await_group_gone():
                return True
        return False

    def terminate_alone(self) -> bool:
        """SIGTERM then SIGKILL this one pid; return whether it is gone.

        A pid that no longer names the recorded process is treated as gone and
        never signalled.
        """
        for sig in (signal.SIGTERM, signal.SIGKILL):
            if self.identity() != "same":
                return True
            try:
                os.kill(self._pid, sig)
            except ProcessLookupError:
                return True
            except PermissionError:
                return False
            if self._await_gone():
                return True
        return self.identity() != "same" or self.is_gone()

    def _await_gone(self) -> bool:
        deadline = time.monotonic() + GRACE_SECONDS
        while time.monotonic() < deadline:
            if self.identity() != "same" or self.is_gone():
                return True
            time.sleep(0.05)
        return self.identity() != "same" or self.is_gone()

    def _await_group_gone(self) -> bool:
        deadline = time.monotonic() + GRACE_SECONDS
        while time.monotonic() < deadline:
            if not self.group_alive():
                return True
            time.sleep(0.05)
        return not self.group_alive()

    @staticmethod
    def _fields(pid: int) -> list[str]:
        """Return stat fields 3 onward; the command name may contain spaces."""
        stat = Path(f"/proc/{pid}/stat").read_text()
        return stat.rsplit(")", 1)[1].split()
