"""What the calling thread and its process have used, as the platform says."""

from __future__ import annotations

import resource
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from collections.abc import Callable

__all__ = ["ProcessUsage", "ThreadUsage", "ThreadUsageReader", "UsageReading"]

# Linux only; the first two figures are nanoseconds run and nanoseconds spent
# runnable without a processor.
_SCHEDSTAT = Path("/proc/thread-self/schedstat")


@dataclass(frozen=True, slots=True)
class ThreadUsage:
    """One thread's running totals, or the change between two of them."""

    running_s: float
    waiting_s: float | None  # None: the platform does not say
    major_faults: int | None  # None: the platform does not count them per thread

    def since(self, earlier: ThreadUsage) -> ThreadUsage:
        """Return what was used after ``earlier`` was read.

        A figure missing from either reading is missing from the change.
        """
        waiting, faults = None, None
        if self.waiting_s is not None and earlier.waiting_s is not None:
            waiting = self.waiting_s - earlier.waiting_s
        if self.major_faults is not None and earlier.major_faults is not None:
            faults = self.major_faults - earlier.major_faults
        return ThreadUsage(self.running_s - earlier.running_s, waiting, faults)

    def describe(self, span_s: float) -> str:
        """Split ``span_s`` seconds into run, waited and the rest, with the faults."""
        waiting = "unavailable"
        rest = "otherwise (including any wait for a processor)"
        accounted = self.running_s
        if self.waiting_s is not None:
            waiting = f"{self.waiting_s:.2f} s"
            rest = "otherwise"
            accounted += self.waiting_s
        faults = "unavailable" if self.major_faults is None else self.major_faults
        return (
            f"running {self.running_s:.2f} s, waiting for a processor {waiting}, "
            f"{rest} {max(0.0, span_s - accounted):.2f} s, major page faults {faults}"
        )


@dataclass(frozen=True, slots=True)
class ProcessUsage:
    """Every thread's running totals together, or the change between two of them."""

    cpu_s: float
    major_faults: int

    @classmethod
    def read(cls) -> Self:
        """Return this process's totals so far."""
        faults = resource.getrusage(resource.RUSAGE_SELF).ru_majflt
        return cls(time.process_time(), faults)

    def since(self, earlier: ProcessUsage) -> ProcessUsage:
        """Return what was used after ``earlier`` was read."""
        return ProcessUsage(
            self.cpu_s - earlier.cpu_s, self.major_faults - earlier.major_faults
        )

    def describe(self) -> str:
        """Say the processor time and the major faults."""
        return (
            f"processor time {self.cpu_s:.2f} s, major page faults {self.major_faults}"
        )


@dataclass(frozen=True, slots=True)
class UsageReading:
    """One thread and its whole process, read together."""

    thread: ThreadUsage
    process: ProcessUsage

    def since(self, earlier: UsageReading) -> UsageReading:
        """Return what both used after ``earlier`` was read."""
        return UsageReading(
            self.thread.since(earlier.thread), self.process.since(earlier.process)
        )


@final
class ThreadUsageReader:
    """Read the totals of whichever thread calls ``read``."""

    _cpu_clock: Callable[[], float]
    _schedstat: Path
    _major_faults: Callable[[], int | None]  # None: not counted per thread
    __slots__ = ("_cpu_clock", "_major_faults", "_schedstat")

    def __new__(
        cls,
        *,
        cpu_clock: Callable[[], float],
        schedstat: Path,
        major_faults: Callable[[], int | None],  # None: not counted per thread
    ) -> Self:
        self = super().__new__(cls)
        self._cpu_clock = cpu_clock
        self._schedstat = schedstat
        self._major_faults = major_faults
        return self

    @classmethod
    def standard(cls) -> Self:
        """Build the reader of this platform's own counters."""
        return cls(
            cpu_clock=time.thread_time,
            schedstat=_SCHEDSTAT,
            major_faults=cls._thread_major_faults,
        )

    def read(self) -> ThreadUsage:
        """Return the calling thread's totals so far."""
        return ThreadUsage(self._cpu_clock(), self._waiting_s(), self._major_faults())

    def _waiting_s(self) -> float | None:  # None: the platform does not say
        try:
            running_ns, waiting_ns, _slices = self._schedstat.read_text().split()
        except OSError:
            # This runs in the swap callback, where an error closes the window.
            return None
        # A kernel that keeps no scheduling figures prints zeros, and a thread
        # that is reading this has certainly run.
        return None if running_ns == "0" else int(waiting_ns) / 1e9

    @staticmethod
    def _thread_major_faults() -> int | None:  # None: not counted per thread
        # macOS counts faults for the whole process only.
        who = getattr(resource, "RUSAGE_THREAD", None)
        return None if who is None else resource.getrusage(who).ru_majflt
