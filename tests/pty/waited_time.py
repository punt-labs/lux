"""Time that passes only when the code under test sleeps.

A budget measured on the real clock also counts whatever else the machine did. Here
it counts the waits the code chose, so the result is the same on every machine.
"""

from __future__ import annotations

import time
from contextlib import contextmanager
from typing import TYPE_CHECKING, Self, final
from unittest.mock import patch

if TYPE_CHECKING:
    from collections.abc import Generator


@final
class WaitedTime:
    """A monotonic clock moved on by each sleep, and by nothing else."""

    _started: float
    _now: float
    __slots__ = ("_now", "_started")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._started = self._now = time.monotonic()
        return self

    @classmethod
    @contextmanager
    def measured(cls) -> Generator[Self]:
        """Stand in for the clock and the sleeps of the calling thread's code."""
        clock = cls()
        with (
            patch("time.monotonic", clock.monotonic),
            patch("time.sleep", clock.sleep),
        ):
            yield clock

    @property
    def waited(self) -> float:
        """Seconds slept since the clock was made."""
        return self._now - self._started

    def monotonic(self) -> float:
        """Return the time now."""
        return self._now

    def sleep(self, seconds: float) -> None:
        """Pass ``seconds`` without waiting for them."""
        self._now += seconds
