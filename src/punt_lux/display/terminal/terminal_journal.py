"""Tell one terminal's story in the log: what happened to it and how it performed.

Every line names the terminal and the Hub that owns it. Nothing typed or shown
is recorded, only counts, sizes and durations. Keystrokes and output are far too
frequent for a line each, so they are summed and reported once a minute while
there is traffic, and whenever the terminal stops.
"""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, Self, final

from punt_lux.kernel.usage import TERMINAL_USAGE

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.kernel.usage import InputDropReason

__all__ = ["TerminalJournal"]

logger = logging.getLogger(__name__)

_SUMMARY_EVERY_S = 60.0
_DROP_CAUSES: dict[InputDropReason, str] = {
    "paused": "input is paused",
    "screen_not_shown": "the screen was not yet in front of the user",
    "not_attached": "no screen is attached",
}


@final
class _Traffic:
    """What one reporting window saw; counts and durations, never bytes."""

    since: float
    writes: int
    output_bytes: int
    replies: list[float]  # ms from an unanswered input to the next output
    __slots__ = ("output_bytes", "replies", "since", "writes")

    def __new__(cls, since: float) -> Self:
        self = super().__new__(cls)
        self.since, self.writes, self.output_bytes, self.replies = since, 0, 0, []
        return self

    def describe(self, now: float) -> str:
        timing = "no replies to time"
        if self.replies:
            ordered = sorted(self.replies)
            p95 = ordered[(len(ordered) * 95 + 99) // 100 - 1]
            timing = (
                f"reply time median {ordered[(len(ordered) - 1) // 2]:.0f} ms, "
                f"p95 {p95:.0f} ms, max {ordered[-1]:.0f} ms "
                f"over {len(ordered)} replies"
            )
        return (
            f"{now - self.since:.0f} s: {self.writes} input writes, "
            f"{self.output_bytes} output bytes, {timing}"
        )


@final
class TerminalJournal:
    """One terminal replica's log and usage; the render thread alone uses it."""

    _name: str  # the terminal and its Hub, as every line names them
    _clock: Callable[[], float]
    _traffic: _Traffic
    _dropped: dict[InputDropReason, int]  # since input last got through
    _asked_at: float | None
    _sent_at: float | None  # oldest input no output has followed
    _state: str  # the last state reported, so a repeat says nothing
    __slots__ = (
        "_asked_at",
        "_clock",
        "_dropped",
        "_name",
        "_sent_at",
        "_state",
        "_traffic",
    )

    def __new__(cls, name: str, clock: Callable[[], float] = time.monotonic) -> Self:
        self = super().__new__(cls)
        self._name, self._clock = name, clock
        self._traffic = _Traffic(clock())
        self._dropped = {}
        self._asked_at = self._sent_at = None
        self._state = ""
        logger.info("%s: shown by this Display", name)
        return self

    def asked(self) -> None:
        """Start timing an attach request."""
        self._asked_at = self._clock()

    def ready(self) -> None:
        """Report a screen that is up and taking input."""
        self._state = "ready"
        asked, self._asked_at = self._asked_at, None
        if asked is None:
            logger.info("%s: screen ready", self._name)
            return
        elapsed_ms = (self._clock() - asked) * 1000
        TERMINAL_USAGE.attached(elapsed_ms)
        logger.info("%s: screen ready %.0f ms after attach", self._name, elapsed_ms)

    def stopped(self, state: str, reason: str) -> None:
        """Report that the screen is gone; ``reason`` is already safe to log."""
        self._sent_at = None
        if (report := f"{state}: {reason}") == self._state:
            return
        self._state = report
        self.summarize()
        self._report_drops("not_attached", "screen_not_shown")
        logger.info("%s: %s", self._name, report)

    def sent(self) -> None:
        """Count one write of input that went to the program."""
        self._summarize_if_due()
        self._report_drops("not_attached", "screen_not_shown")
        self._traffic.writes += 1
        if self._sent_at is None:
            self._sent_at = self._clock()

    def received(self, size: int) -> None:
        """Count output, and time it if input was waiting for some."""
        self._summarize_if_due()
        self._traffic.output_bytes += size
        sent, self._sent_at = self._sent_at, None
        if sent is None:
            return
        elapsed_ms = (self._clock() - sent) * 1000
        self._traffic.replies.append(elapsed_ms)
        TERMINAL_USAGE.replied(elapsed_ms)

    def dropped(self, reason: InputDropReason) -> None:
        """Count input that was discarded; say so the first time for each reason."""
        TERMINAL_USAGE.dropped(reason)
        count = self._dropped.get(reason, 0)
        self._dropped[reason] = count + 1
        if not count:
            logger.info(
                "%s: dropping input because %s", self._name, _DROP_CAUSES[reason]
            )

    def resumed(self, paused_s: float) -> None:
        """Report the resume chord ending a pause of ``paused_s`` seconds."""
        TERMINAL_USAGE.resumed(paused_s * 1000)
        logger.info(
            "%s: input resumed by Ctrl+Shift+Space after %.1f s; "
            "%d input writes were dropped",
            self._name,
            paused_s,
            self._dropped.pop("paused", 0),
        )

    def summarize(self) -> None:
        """Report the traffic since the last report, if there was any."""
        now = self._clock()
        traffic, self._traffic = self._traffic, _Traffic(now)
        if traffic.writes or traffic.output_bytes:
            logger.info("%s: %s", self._name, traffic.describe(now))

    def _summarize_if_due(self) -> None:
        if self._clock() - self._traffic.since >= _SUMMARY_EVERY_S:
            self.summarize()

    def _report_drops(self, *reasons: InputDropReason) -> None:
        for reason in reasons:
            if count := self._dropped.pop(reason, 0):
                logger.info(
                    "%s: dropped %d input writes while %s",
                    self._name,
                    count,
                    _DROP_CAUSES[reason],
                )
