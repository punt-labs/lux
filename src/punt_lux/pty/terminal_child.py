"""A terminal process group, held unreaped until its last group signal is sent."""

from __future__ import annotations

import math
import signal
import time
from typing import TYPE_CHECKING, Self

from punt_lux.pty.leader_status import LeaderStatus
from punt_lux.pty.process_group import ProcessGroup

if TYPE_CHECKING:
    from punt_lux.pty.record_fields import RecordFields


class TerminalChild:
    _pid: int
    _deadline: float | None  # None until group shutdown starts.
    _status: LeaderStatus
    _group: ProcessGroup

    def __new__(cls, pid: int) -> Self:
        if type(pid) is not int or pid <= 0:
            raise ValueError("child pid must be positive")
        self = super().__new__(cls)
        self._pid = pid
        self._deadline = None
        self._status = LeaderStatus(pid)
        self._group = ProcessGroup(pid, self._status)
        return self

    def record(self) -> dict[str, object]:
        """Return the child for a hand-over."""
        return {
            "pid": self._pid,
            "deadline": math.inf if self._deadline is None else self._deadline,
            "status": self._status.record(),
        }

    @classmethod
    def from_record(cls, fields: RecordFields) -> Self:
        """Take back a child that ``exec`` left this process the parent of."""
        self = cls(fields.integer("pid"))
        deadline = fields.number("deadline")
        self._deadline = None if math.isinf(deadline) else deadline
        self._status = LeaderStatus.from_record(self._pid, fields.child("status"))
        self._group = ProcessGroup(self._pid, self._status)
        return self

    @property
    def pid(self) -> int:
        return self._pid

    @property
    def reaped(self) -> bool:
        return self._status.reaped

    @property
    def exit_code(self) -> int | None:
        return self._status.exit_code

    def stop(self, grace_s: float = 0.3, until: float | None = None) -> bool:
        if not self._status.reaped and self._deadline is None:
            self._group.signal(signal.SIGHUP, until)
            self._deadline = time.monotonic() + grace_s
        return self.poll(until)

    def poll(self, until: float | None = None) -> bool:
        """Advance cleanup; ``until`` is the caller's deadline for any group signal."""
        if self._status.reaped:
            return True
        if self._deadline is None:
            return self._status.exited() and self.stop(until=until)
        if time.monotonic() < self._deadline:
            return False
        self._group.signal(signal.SIGKILL, until)
        return self._status.reap()

    def finish(self) -> None:
        """Bounded cleanup only for construction failure, before ownership transfers."""
        deadline = time.monotonic() + 0.7  # the whole cleanup, group signals included
        self.stop(until=deadline)
        while not self.poll(deadline):
            if time.monotonic() >= deadline:
                raise TimeoutError(f"terminal child {self._pid} could not be reaped")
            time.sleep(0.01)
