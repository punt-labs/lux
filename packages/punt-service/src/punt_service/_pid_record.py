"""PidRecord -- a service's own record of which process it is."""

from __future__ import annotations

from typing import Protocol

__all__ = ["PidRecord"]


class PidRecord(Protocol):
    """The pid a service itself recorded, from its pid file or its socket owner."""

    def recorded_pid(self) -> int | None:
        """Return the recorded pid, or ``None`` when the service recorded none."""

    def source(self) -> str:
        """Name where the pid is recorded, for an error message."""
        ...
