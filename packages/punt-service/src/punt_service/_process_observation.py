"""ProcessObservation -- what one lookup of a service's process saw."""

from __future__ import annotations

from dataclasses import dataclass
from typing import final

__all__ = ["ProcessObservation"]


@final
@dataclass(frozen=True, slots=True)
class ProcessObservation:
    """What one lookup saw: the service's record and every process of its name."""

    process_name: str
    source: str
    recorded: int | None  # None: the record named no usable pid.
    holders: frozenset[int]

    @property
    def pid(self) -> int | None:
        """Return the recorded pid while a process of this name holds it."""
        return self.recorded if self.recorded in self.holders else None

    def mismatch(self, holder: int) -> str:
        """Explain a ``holder`` of our name that the record does not name."""
        return (
            f"pid {holder} holds the port and is running as {self.process_name}, "
            f"but {self.summary()}"
        )

    def since(self, before: int | None) -> str:
        """Describe this observation against the pid the service started from."""
        was = "was not running" if before is None else f"was pid {before}"
        return f"{was}; last seen: {self.summary()}"

    def summary(self) -> str:
        """Describe the record and the running processes for an error message."""
        recorded = "no usable pid" if self.recorded is None else f"pid {self.recorded}"
        running = ", ".join(map(str, sorted(self.holders))) or "none"
        return (
            f"{self.source} records {recorded}; "
            f"{self.process_name} is running as pid: {running}"
        )
