"""How fast to retry a refusal, and when it is worth saying so again."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Self


@dataclass(frozen=True, slots=True)
class Pause:
    """What to do after one refusal: the wait, the wait after it, and the logging."""

    attempt: int
    delay: float
    next_delay: float
    log: bool


class RetryPacing:
    """Double the wait to a cap; log the first refusal, the cap, then reminders.

    A refusal that repeats for hours must not fill the log, and must not go
    unreported either: the first is logged, the one that reaches the cap is
    logged once more, and every ``remind_every``-th attempt after that.
    """

    _cap: float
    _remind_every: int
    _attempt: int
    _delay: float

    def __new__(cls, first: float, cap: float, remind_every: int) -> Self:
        self = super().__new__(cls)
        self._cap, self._remind_every = cap, remind_every
        self._attempt, self._delay = 0, first
        return self

    @property
    def attempts_made(self) -> int:
        """How many attempts have been made, counting the one in progress."""
        return self._attempt + 1

    def worth_reporting_success(self) -> bool:
        """Whether a success now follows refusals, so it is worth a log line."""
        return self._attempt > 0

    def refused(self) -> Pause:
        """Count one more refusal and return its pause."""
        self._attempt += 1
        delay, self._delay = self._delay, min(self._delay * 2, self._cap)
        reached_cap = delay < self._cap <= self._delay
        reminder = self._attempt % self._remind_every == 0
        return Pause(
            self._attempt,
            delay,
            self._delay,
            self._attempt == 1 or reached_cap or reminder,
        )
