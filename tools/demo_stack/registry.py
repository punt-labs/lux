"""StackRegistry — find and stop every demo stack on the machine."""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path
from typing import Self, final

from tools.demo_stack.errors import StackError
from tools.demo_stack.root_processes import RootProcesses
from tools.demo_stack.state import ROOT_PARENT, ROOT_PREFIX, ROOT_STATE_NAME, StackState
from tools.demo_stack.stopper import StackStopper

_MINUTE, _HOUR, _DAY = 60, 3600, 86400
UNRECORDED = "started by an older demo-stack, or start crashed before its first save"


@final
class StackRegistry:
    """The ``lux-demo-*`` directories under one parent, whichever checkout made them.

    Every stack keeps its own copy of its state in its root, so discovery needs
    no checkout state file. Stopping goes through ``StackStopper``, which signals
    only recorded pids it has confirmed still run the recorded program.
    """

    _parent: Path
    _clock: Callable[[], float]
    __slots__ = ("_clock", "_parent")

    def __new__(
        cls, parent: Path = ROOT_PARENT, clock: Callable[[], float] = time.time
    ) -> Self:
        self = super().__new__(cls)
        self._parent = parent
        self._clock = clock
        return self

    def roots(self) -> list[Path]:
        """Return every stack root under the parent, oldest name first."""
        try:
            entries = sorted(self._parent.iterdir())
        except OSError as exc:
            msg = f"cannot read {self._parent}: {exc}"
            raise StackError(msg) from exc
        return [e for e in entries if e.name.startswith(ROOT_PREFIX) and self._owns(e)]

    def listing(self) -> list[str]:
        """Return the report lines `list` prints: one block per stack root."""
        roots = self.roots()
        if not roots:
            return ["no demo stacks"]
        lines: list[str] = []
        for root in roots:
            lines += self._describe(root)
        return lines

    def stop(self, root: Path) -> list[str]:
        """Stop one stack and remove its root; return one report line per child.

        Raises:
            StackError: the path is not a stack root under the parent, has no
                readable state, or a child could not be stopped safely.
        """
        if not self._owns(root):
            msg = (
                f"{root} is not a demo stack root: expected a direct "
                f"{self._parent}/{ROOT_PREFIX}* directory"
            )
            raise StackError(msg)
        path = root / ROOT_STATE_NAME
        if not path.is_file():
            return self._stop_unrecorded(root)
        if StackState.load(path).root.resolve() != root.resolve():
            msg = f"{path} names a different root; refusing to act on {root}"
            raise StackError(msg)
        return StackStopper(path, self._parent).stop()

    def stop_all(self) -> list[str]:
        """Stop every stack, continuing past failures; return the report lines.

        Raises:
            StackError: one or more stacks could not be stopped; the message
                lists each failure and the notes carry what was stopped.
        """
        report: list[str] = []
        failures: list[str] = []
        for root in self.roots():
            try:
                report += [f"{root}: {line}" for line in self.stop(root)]
                report.append(f"{root}: removed")
            except (StackError, OSError) as exc:
                failures.append(f"{root}: {exc}")
        if failures:
            error = StackError("; ".join(failures))
            for line in report:
                error.add_note(line)
            raise error
        return report

    def _owns(self, root: Path) -> bool:
        """Return whether ``root`` is a real directory directly under the parent."""
        return (
            root.is_dir()
            and not root.is_symlink()
            and root.resolve().parent == self._parent.resolve()
            and root.name.startswith(ROOT_PREFIX)
        )

    def _stop_unrecorded(self, root: Path) -> list[str]:
        """Stop a root that has no state file, found by what its processes carry."""
        report: list[str] = []
        survivors: list[str] = []
        for process in RootProcesses(root).find():
            if process.terminate_alone():
                report.append(f"pid {process.pid}: stopped")
            else:
                survivors.append(f"pid {process.pid}")
        if survivors:
            msg = (
                f"{', '.join(survivors)} still running after SIGKILL; {root} kept: "
                "kill them by hand and retry `stop`"
            )
            raise StackError(msg)
        StackStopper.remove(root)
        return report

    def _describe(self, root: Path) -> list[str]:
        """Describe one root; a failure to read it is that root's line, no more."""
        try:
            return self._describe_root(root)
        except (StackError, OSError) as exc:
            return [f"{root}  cannot be read: {exc}"]

    def _describe_root(self, root: Path) -> list[str]:
        age = self._age(self._clock() - root.stat().st_mtime)
        path = root / ROOT_STATE_NAME
        if not path.is_file():
            return self._describe_unrecorded(root, age)
        state = StackState.load(path)
        status = "running" if state.is_live() else "no live process"
        head = f"{root}  age {age}  {state.hub_url}  {status}"
        return [head, *(f"  {line}" for line in state.liveness_lines())]

    @staticmethod
    def _describe_unrecorded(root: Path, age: str) -> list[str]:
        head = f"{root}  age {age}  {UNRECORDED}"
        found = RootProcesses(root).find()
        if not found:
            return [f"{head}; no live process"]
        return [head, *(f"  pid {p.pid}: alive" for p in found)]

    @staticmethod
    def _age(seconds: float) -> str:
        whole = max(int(seconds), 0)
        if whole >= _DAY:
            return f"{whole // _DAY}d{whole % _DAY // _HOUR}h"
        if whole >= _HOUR:
            return f"{whole // _HOUR}h{whole % _HOUR // _MINUTE}m"
        return f"{whole // _MINUTE}m"
