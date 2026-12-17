"""ServiceProcess -- the one process a service's own pid record names."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_service._backends import pgrep_pids
from punt_service._process_observation import ProcessObservation

if TYPE_CHECKING:
    from punt_service._pid_record import PidRecord

__all__ = ["ServiceProcess"]


@final
class ServiceProcess:
    """Identify a service's process by its own pid record, never by name order.

    Several processes can share one ``setproctitle`` name -- a demo stack, another
    checkout's daemon -- so the name alone cannot say which one is the service. The
    record names it; the name only confirms that the recorded pid has not been
    reused by an unrelated process.
    """

    __slots__ = ("_last", "_process_name", "_record")
    _process_name: str
    _record: PidRecord
    _last: ProcessObservation

    def __new__(cls, process_name: str, record: PidRecord) -> Self:
        """Bind a process title to the record that says which holder is ours."""
        self = super().__new__(cls)
        self._process_name = process_name
        self._record = record
        self._last = ProcessObservation(
            process_name, record.source(), None, frozenset()
        )
        return self

    def pid(self) -> int | None:
        """Return the recorded pid while a process of this name holds it.

        ``None`` is the documented absence: nothing recorded, or the recorded
        process is gone. A lookup failure propagates -- it is not absence.
        """
        self._last = ProcessObservation(
            self._process_name,
            self._record.source(),
            self._record.recorded_pid(),
            pgrep_pids(self._process_name),
        )
        return self._last.pid

    @property
    def last_observation(self) -> ProcessObservation:
        """Return what the latest :meth:`pid` lookup saw."""
        return self._last
