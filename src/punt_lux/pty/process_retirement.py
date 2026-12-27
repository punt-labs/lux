"""Retain closing processes until pump-driven reaping completes."""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, ClassVar, Self

from punt_lux.pty.process_port import ProcessPort

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.pty.record_fields import RecordFields
    from punt_lux.pty.spawn_failure import ProcessLeftBehindError

logger = logging.getLogger(__name__)


class ProcessRetirement:
    BUDGET_S: ClassVar[float] = 0.7  # all of shutdown, process signals included

    _processes: dict[str, ProcessPort]
    _errors: dict[str, Exception]

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._processes = {}
        self._errors = {}
        return self

    @property
    def inherited_descriptors(self) -> tuple[int, ...]:
        """What a hand-over must leave open for the processes still being ended."""
        return tuple(
            fd
            for process in self._processes.values()
            for fd in process.inherited_descriptors
        )

    def record(self) -> list[dict[str, object]]:
        """Return the processes still being ended, for a hand-over."""
        return [
            {
                "name": name,
                "process": process.record(),
                "error": [str(self._errors[name])] if name in self._errors else [],
            }
            for name, process in self._processes.items()
        ]

    def resume(
        self,
        entries: tuple[RecordFields, ...],
        adopt: Callable[[RecordFields], ProcessPort],
    ) -> None:
        """Carry on ending what was being ended before this code started."""
        for item in entries:
            name = item.text("name")
            self._processes[name] = adopt(item.child("process"))
            if item.plain().get("error"):
                self._errors[name] = OSError("ending this process failed before")

    def __len__(self) -> int:
        return len(self._processes)

    def contains(self, name: str) -> bool:
        return name in self._processes

    def add(self, name: str, process: ProcessPort) -> None:
        self._processes[name] = process

    def adopt(self, name: str, left: ProcessLeftBehindError) -> None:
        """Hold a process a failed start could not end, so shutdown ends it.

        It counts against the session limit until it is gone.
        """
        self._processes[name] = left.process
        self.report(name, left)

    def report(self, name: str, left: ProcessLeftBehindError) -> None:
        """Log a failed start with its cause and traceback, for the daemon's log.

        The line says whether the process ended or is still held.
        """
        state = "process still held" if name in self._processes else "process ended"
        logger.error(
            "terminal %s: %s (%s); %s",
            name,
            left,
            left.cause,
            state,
            exc_info=left.__cause__,
        )

    def failed(self, name: str) -> bool:
        """Whether ending ``name``'s process has raised, so it may never end."""
        return name in self._processes and name in self._errors

    def forget(self, name: str) -> None:
        del self._processes[name]
        self._errors.pop(name, None)

    def stop(self, name: str, until: float | None = None) -> None:
        """Ask ``name``'s process to end, within the ``until`` deadline if given."""
        if self._processes[name].close(until=until):
            self.forget(name)

    def survivors(self) -> dict[str, int]:
        """Return each process still held, by session name, with its pid."""
        return {name: process.pid for name, process in self._processes.items()}

    def describe(self) -> list[dict[str, object]]:
        return [
            {"session": name, "pid": process.pid, "cleanup_pending": True}
            for name, process in self._processes.items()
        ]

    def pump(self, until: float | None = None) -> None:
        for name in list(self._processes):
            try:
                self.stop(name, until)
            except OSError as error:
                if name not in self._errors:
                    logger.exception("Terminal cleanup still pending for %s", name)
                self._errors[name] = error

    def close(self, until: float | None = None) -> list[Exception]:
        failures: list[Exception] = []
        deadline = until if until is not None else time.monotonic() + self.BUDGET_S
        for name in list(self._processes):
            try:
                self.stop(name, deadline)
            except (OSError, RuntimeError) as error:
                failures.append(error)
        while self._processes and time.monotonic() < deadline:
            self.pump(deadline)
            time.sleep(0.01)
        if self._processes:
            failures.extend(self._errors.values())
            failures.append(
                TimeoutError(f"terminal cleanup pending: {sorted(self._processes)}")
            )
        return failures
