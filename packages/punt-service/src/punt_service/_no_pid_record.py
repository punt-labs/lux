"""NoPidRecord -- the pid record of a service that keeps none."""

from __future__ import annotations

from typing import final

__all__ = ["NoPidRecord"]


@final
class NoPidRecord:
    """Never claims a process; for services with no port to check ownership of."""

    __slots__ = ()

    def recorded_pid(self) -> int | None:
        """Return ``None``: nothing was recorded."""
        return None

    def source(self) -> str:
        """Name the absence of any record."""
        return "no pid record"
