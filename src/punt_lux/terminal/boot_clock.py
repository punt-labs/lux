"""Seconds since this machine booted, counting the time it slept."""

from __future__ import annotations

import time
from typing import final

__all__ = ["BootClock"]


@final
class BootClock:
    """The clock an age on one machine and a run time on another are told by."""

    # macOS counts sleep in CLOCK_MONOTONIC; Linux needs CLOCK_BOOTTIME.
    _ID: int = getattr(time, "CLOCK_BOOTTIME", time.CLOCK_MONOTONIC)

    @classmethod
    def seconds(cls) -> float:
        """Return the seconds since boot."""
        return time.clock_gettime(cls._ID)
