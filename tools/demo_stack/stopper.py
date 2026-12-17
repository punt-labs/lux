"""StackStopper — stop a recorded stack and remove its private directory."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Self, final

from tools.demo_stack.errors import StackError
from tools.demo_stack.lock import StackLock
from tools.demo_stack.process import StackProcess
from tools.demo_stack.state import (
    PROCESS_ORDER,
    ROOT_PARENT,
    ProcessName,
    StackState,
)


@final
class StackStopper:
    """Stop only the processes this stack started, then delete its directory.

    A state file can outlive its processes, and a pid can be reused. Each child
    is checked against its recorded start time and executable before any signal,
    and the directory is removed only if it is a ``/tmp/lux-demo-*`` directory.
    """

    _state_path: Path
    _parent: Path
    __slots__ = ("_parent", "_state_path")

    def __new__(cls, state_path: Path, parent: Path = ROOT_PARENT) -> Self:
        self = super().__new__(cls)
        self._state_path = state_path
        self._parent = parent
        return self

    def stop(self) -> list[str]:
        """Stop everything recorded; return one report line per child.

        Raises:
            StackError: the state names a directory that is not a demo root; a
                child survived SIGKILL, was skipped because its pid is no longer
                the process we started, or changed executable; or the directory
                could not be fully removed. The state file is kept each time.
        """
        with StackLock(self._state_path):
            return self._stop_locked()

    def _stop_locked(self) -> list[str]:
        state = StackState.load(self._state_path)
        if not state.is_demo_root(self._parent):
            msg = (
                f"refusing to act on {state.root}: not a /tmp/lux-demo-* directory; "
                f"check {self._state_path} and remove it by hand if it is stale"
            )
            raise StackError(msg)
        report: list[str] = []
        problems: list[str] = []
        recorded = state.processes
        for name in reversed(PROCESS_ORDER):
            if name in recorded:
                self._stop_one(name, recorded[name], report, problems)
        if problems:
            msg = (
                f"{'; '.join(problems)}. State kept at {self._state_path}: fix the "
                "above (kill a survivor by hand, or delete the state file once you "
                "are sure the stack is gone) and retry `stop`."
            )
            raise StackError(msg)
        self._remove(state.root)
        StackState.forget(self._state_path)
        return report

    @staticmethod
    def _stop_one(
        name: ProcessName,
        process: StackProcess,
        report: list[str],
        problems: list[str],
    ) -> None:
        label = f"{name} (pid {process.pid})"
        identity = process.identity()
        if identity == "gone" and not process.group_alive():
            report.append(f"{label}: already exited")
        elif identity == "reused":
            problems.append(f"{label} skipped: the pid now belongs to another process")
        elif identity == "exe-changed":
            problems.append(f"{label} skipped: its executable changed unexpectedly")
        elif process.terminate():
            report.append(f"{label}: stopped")
        else:
            problems.append(f"{label} still running after SIGKILL")

    @staticmethod
    def _remove(root: Path) -> None:
        left: list[str] = []

        def note(_func: object, path: str, exc: BaseException) -> None:
            if not isinstance(exc, FileNotFoundError):  # already gone is the goal
                left.append(f"{path} ({exc})")

        shutil.rmtree(root, onexc=note)
        if left:
            msg = f"could not remove everything under {root}: {'; '.join(left[:5])}"
            raise StackError(msg)
