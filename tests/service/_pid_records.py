"""A pid record test double: the pid a service says it recorded."""

from __future__ import annotations

from typing import Self, final

from punt_service import ServiceProcess

__all__ = ["SERVICE_PID", "FixedPid", "display_process"]


@final
class FixedPid:
    """Record one fixed pid (or none), as a service's pid file would."""

    __slots__ = ("_pid",)
    _pid: int | None

    def __new__(cls, pid: int | None) -> Self:
        self = super().__new__(cls)
        self._pid = pid
        return self

    def recorded_pid(self) -> int | None:
        return self._pid

    def source(self) -> str:
        return "fixed pid record"


# The patch target for a restart check's process lookup.
SERVICE_PID = "punt_service._service_process.ServiceProcess.pid"


def display_process(pid: int | None = 501) -> ServiceProcess:
    """Return a Display process whose record names ``pid``."""
    return ServiceProcess("luxd-display", FixedPid(pid))
