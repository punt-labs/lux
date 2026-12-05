"""Retain closing processes until pump-driven reaping completes."""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, Self

from punt_lux.pty.process_port import ProcessPort

if TYPE_CHECKING:
    from punt_lux.pty.spawn_failure import ProcessLeftBehindError

logger = logging.getLogger(__name__)


class ProcessRetirement:
    _processes: dict[str, ProcessPort]
    _errors: dict[str, Exception]

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._processes = {}
        self._errors = {}
        return self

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

    def stop(self, name: str) -> None:
        if self._processes[name].close():
            self.forget(name)

    def survivors(self) -> dict[str, int]:
        """Return each process still held, by session name, with its pid."""
        return {name: process.pid for name, process in self._processes.items()}

    def describe(self) -> list[dict[str, object]]:
        return [
            {"session": name, "pid": process.pid, "cleanup_pending": True}
            for name, process in self._processes.items()
        ]

    def pump(self) -> None:
        for name in list(self._processes):
            try:
                self.stop(name)
            except OSError as error:
                if name not in self._errors:
                    logger.exception("Terminal cleanup still pending for %s", name)
                self._errors[name] = error

    def close(self) -> list[Exception]:
        failures: list[Exception] = []
        for name in list(self._processes):
            try:
                self.stop(name)
            except (OSError, RuntimeError) as error:
                failures.append(error)
        deadline = time.monotonic() + 0.7
        while self._processes and time.monotonic() < deadline:
            self.pump()
            time.sleep(0.01)
        if self._processes:
            failures.extend(self._errors.values())
            failures.append(
                TimeoutError(f"terminal cleanup pending: {sorted(self._processes)}")
            )
        return failures
