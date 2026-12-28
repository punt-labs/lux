"""The pauses of a Display that was running before the test's terminals started."""

from __future__ import annotations

from itertools import chain
from typing import final

from punt_lux.display.terminal.input_pauses import InputPauses
from punt_lux.terminal.boot_clock import BootClock

__all__ = ["RunningDisplay"]


@final
class RunningDisplay:
    """A Display an hour old, so a terminal a test opens under it is new to it."""

    _UPTIME_S = 3600.0

    @classmethod
    def pauses(cls) -> InputPauses:
        started = BootClock.seconds() - cls._UPTIME_S
        readings = chain((started,), iter(BootClock.seconds, None))
        return InputPauses(lambda: next(readings))
