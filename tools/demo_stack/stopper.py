"""StackStopper — stop a recorded stack and remove its private directory."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Self, final

from tools.demo_stack.errors import StackError
from tools.demo_stack.state import PROCESS_ORDER, StackState


@final
class StackStopper:
    """Stop only the processes this stack started, then delete its directory.

    A state file can outlive its processes, and a pid can be reused. Each child
    is checked against its recorded start time and executable before any signal,
    and the directory is removed only if it is a ``/tmp/lux-demo-*`` directory.
    """

    _state_path: Path
    __slots__ = ("_state_path",)

    def __new__(cls, state_path: Path) -> Self:
        self = super().__new__(cls)
        self._state_path = state_path
        return self

    def stop(self) -> list[str]:
        """Stop everything recorded; return one report line per child.

        Raises:
            StackError: the state names a directory that is not a demo root, or
                a child survived SIGKILL (the state file is kept for a retry).
        """
        state = StackState.load(self._state_path)
        if not state.is_demo_root():
            msg = (
                f"refusing to act on {state.root}: not a /tmp/lux-demo-* directory; "
                f"check {self._state_path} and remove it by hand if it is stale"
            )
            raise StackError(msg)
        report: list[str] = []
        survivors: list[str] = []
        recorded = state.processes
        for name in reversed(PROCESS_ORDER):
            if name not in recorded:
                continue
            process = recorded[name]
            if process.is_gone():
                report.append(f"{name} (pid {process.pid}): already exited")
            elif not process.matches():
                report.append(
                    f"{name} (pid {process.pid}): skipped, the pid now belongs to "
                    "a process this stack did not start"
                )
            elif process.terminate():
                report.append(f"{name} (pid {process.pid}): stopped")
            else:
                survivors.append(f"{name} (pid {process.pid})")
        if survivors:
            msg = (
                f"still running after SIGKILL: {', '.join(survivors)}; "
                f"state kept at {self._state_path}, retry `stop`"
            )
            raise StackError(msg)
        shutil.rmtree(state.root, ignore_errors=True)
        self._state_path.unlink(missing_ok=True)
        return report
