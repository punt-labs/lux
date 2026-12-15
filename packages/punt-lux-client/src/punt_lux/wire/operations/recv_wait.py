"""``RecvWait`` -- how long one ``topic_recv`` may park on the session inbox."""

from __future__ import annotations

from typing import ClassVar, Self, final

__all__ = ["RecvWait"]


@final
class RecvWait:
    """A validated wait budget: zero polls, up to :attr:`MAX_SECONDS` parks.

    A wait renews the session lease when it starts, as any contact does. A session
    that declared a lease shorter than its wait can lapse mid-wait, and the wait
    then ends with a session-ended error rather than none. The bound
    keeps one call short enough for a caller to retry; a longer wait is made by
    repeating the call. Built once at the caller's boundary, so everything below
    takes a ``RecvWait`` and never re-checks a bare float.
    """

    MAX_SECONDS: ClassVar[float] = 60.0

    _seconds: float
    __slots__ = ("_seconds",)

    def __new__(cls, seconds: float = 0.0) -> Self:
        # Written as a negated range so NaN, which fails every comparison, is refused.
        if not 0.0 <= seconds <= cls.MAX_SECONDS:
            msg = (
                f"timeout_seconds must be between 0 and {cls.MAX_SECONDS:g}, "
                f"got {seconds!r}"
            )
            raise ValueError(msg)
        self = super().__new__(cls)
        self._seconds = float(seconds)
        return self

    @property
    def seconds(self) -> float:
        """Return the longest the call may wait, in seconds."""
        return self._seconds

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, RecvWait):
            return NotImplemented
        return self._seconds == other._seconds

    def __hash__(self) -> int:
        return hash((RecvWait, self._seconds))

    def __repr__(self) -> str:
        return f"RecvWait({self._seconds!r})"
