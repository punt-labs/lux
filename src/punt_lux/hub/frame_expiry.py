"""FrameExpiry — per-frame deadlines and the due set, on a monotonic clock.

A frame may carry an agent-set time-to-live: shown with a ``ttl_seconds``, it is
removed once that many seconds pass with no re-show refreshing it. This component
owns only the bookkeeping — ``frame_id`` to a monotonic deadline — and the two
questions the Hub asks of it: which frames are due now, and how long until the
soonest one. It holds no lock and touches no store; the Hub drives it under the
store lock so arming a deadline and expiring a frame stay atomic against a
concurrent re-show, and so this one small object stays trivially testable with a
fake clock and model-checkable in isolation.

Time is monotonic, not wall-clock: a TTL is a duration, so it must be immune to
clock adjustments. ``due_frames`` reports the due set without consuming it; the
caller (under the store lock) tears each down and only then ``disarm``s it, so a
tear-down that raises leaves the deadline armed to retry rather than consumed and
lost. The store lock, not removal here, is what serialises a concurrent re-show.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from collections.abc import Callable

__all__ = ["FrameExpiry"]


@dataclass(frozen=True, slots=True)
class _Deadline:
    """Access ends at expiry even when cleanup must wait for a retry."""

    expires: float
    attempt: float
    delay: float = 0.25

    def after_failure(self, now: float) -> _Deadline:
        """Back off indefinitely, capping the interval at thirty seconds."""
        return _Deadline(self.expires, now + self.delay, min(30.0, self.delay * 2))


@final
class FrameExpiry:
    """Frame deadlines on a monotonic clock: arm, disarm, and claim the due set."""

    _deadlines: dict[str, _Deadline]
    _now: Callable[[], float]
    __slots__ = ("_deadlines", "_now")

    def __new__(cls, now: Callable[[], float]) -> Self:
        self = super().__new__(cls)
        self._deadlines = {}
        self._now = now
        return self

    def arm(self, frame_id: str, ttl_seconds: float) -> None:
        """Set ``frame_id``'s deadline ``ttl_seconds`` out, replacing any prior one."""
        expires = self._now() + ttl_seconds
        self._deadlines[frame_id] = _Deadline(expires, expires)

    def defer_cleanup(self, frame_id: str) -> None:
        """Delay only a due attempt; another timer may have triggered removal."""
        deadline = self._deadlines.get(frame_id)
        if deadline is not None and deadline.attempt <= (now := self._now()):
            self._deadlines[frame_id] = deadline.after_failure(now)

    def disarm(self, frame_id: str) -> None:
        """Drop ``frame_id``'s deadline so it never expires. Idempotent."""
        self._deadlines.pop(frame_id, None)

    def is_armed(self, frame_id: str) -> bool:
        """Return whether ``frame_id`` has a deadline."""
        return frame_id in self._deadlines

    def checkpoint(self, frame_id: str) -> Callable[[], None]:
        """Capture an armed timer for rollback without restarting its duration."""
        deadline = self._deadlines[frame_id]

        def restore() -> None:
            self._deadlines[frame_id] = deadline

        return restore

    def armed_frames(self) -> frozenset[str]:
        """Return every frame that has a deadline, due or not."""
        return frozenset(self._deadlines)

    def set_deadline(self, frame_id: str, ttl_seconds: float | None) -> None:
        """Arm ``frame_id`` at ``ttl_seconds``, or disarm it when ttl is absent.

        A re-show carries the caller's fresh intent: a new TTL replaces the old
        deadline, and no TTL (``ttl_seconds is None`` — the genuine "permanent"
        state, PY-TS-14) makes the frame permanent, matching whole-UI-resend
        semantics where the latest show wins.
        """
        if ttl_seconds is None:
            self.disarm(frame_id)
        else:
            self.arm(frame_id, ttl_seconds)

    def due_frames(self) -> frozenset[str]:
        """Return expired frames, including those waiting for cleanup."""
        now = self._now()
        return frozenset(k for k, d in self._deadlines.items() if d.expires <= now)

    def cleanup_due(self) -> frozenset[str]:
        """Return frames ready for initial removal or another attempt."""
        now = self._now()
        return frozenset(k for k, d in self._deadlines.items() if d.attempt <= now)

    def seconds_until_next(self) -> float | None:
        """Return the wait until the soonest deadline, or None when none are armed.

        None is the documented "idle" contract (PY-TS-14): no frame is armed, so a
        caller may wait for other work rather than poll. An already-passed deadline
        clamps to ``0.0`` so a caller sweeps at once instead of sleeping a negative
        interval.
        """
        if not self._deadlines:
            return None
        soonest = min(d.attempt for d in self._deadlines.values())
        return max(0.0, soonest - self._now())
