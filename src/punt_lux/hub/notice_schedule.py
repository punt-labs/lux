"""When a wake notice that has not been acted on is sent again."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, ClassVar, Self, final

if TYPE_CHECKING:
    from collections.abc import Callable

__all__ = ["NoticeSchedule"]


@final
class NoticeSchedule:
    """Time the repeats of one unread notice: doubling delays, never giving up.

    A notice can be lost, for instance while Claude Code is busy starting up, and
    the Hub is not told. Repeating it while input stays unread is the only way the
    session learns of the input at all.
    """

    FIRST_SECONDS: ClassVar[float] = 60.0
    CAP_SECONDS: ClassVar[float] = 600.0

    _clock: Callable[[], float]
    # The current delay and the time it ends; zero delay means nothing is armed.
    _gap: float
    _due: float
    __slots__ = ("_clock", "_due", "_gap")

    def __new__(cls, clock: Callable[[], float] = time.monotonic) -> Self:
        """Read the time from ``clock``, in seconds."""
        self = super().__new__(cls)
        self._clock = clock
        self._gap = self._due = 0.0
        return self

    @property
    def is_armed(self) -> bool:
        """Return whether a repeat is waiting to be sent."""
        return self._gap > 0

    @property
    def due_in(self) -> float:
        """Return the seconds until the repeat, zero when overdue.

        Raises:
            LookupError: no notice is outstanding.
        """
        if not self.is_armed:
            msg = "no notice is outstanding"
            raise LookupError(msg)
        return max(0.0, self._due - self._clock())

    def sent(self) -> None:
        """Start over: a notice went out for new input, or some input was read."""
        self._arm(self.FIRST_SECONDS)

    def repeated(self) -> None:
        """Wait twice as long before the next repeat, up to the cap."""
        self._arm(min(self._gap * 2, self.CAP_SECONDS))

    def settle(self) -> None:
        """Drop the repeat: the input was read, or is gone."""
        self._gap = self._due = 0.0

    def _arm(self, gap: float) -> None:
        self._gap = gap
        self._due = self._clock() + gap
