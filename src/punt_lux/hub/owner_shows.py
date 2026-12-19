"""OwnerShows — what the Hub knows of the shows one owner identity sent.

Every show carries a request id, a process nonce plus a counter. The Hub records
what became of it (applied or dropped) until the owner reads it, so an owner that
stopped waiting can ask. An id with no record is answered ``unknown`` and written
as a tombstone, so the Hub never applies a request it has told the owner nothing
about. Outcomes are bounded (:data:`RETAINED` unread, :data:`RETAINED_SECONDS` old);
a tombstone is not an outcome and lives as long as its nonce.

It holds no lock: the caller holds the store lock.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.wire.operations.show_outcome import ShowOutcome

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.wire.model.frame_generation import FrameGeneration
    from punt_lux.wire.model.messages.kept_frame import KeptFrame
    from punt_lux.wire.model.owner_counts import ShowRequestId

__all__ = ["OwnerShows"]


@final
class OwnerShows:
    """One identity's pending shows, unread outcomes and tombstones, under one nonce."""

    RETAINED: ClassVar[int] = 64
    RETAINED_SECONDS: ClassVar[float] = 3600.0

    _clock: Callable[[], float]
    _nonce: str
    _pending: set[ShowRequestId]
    _recorded: dict[ShowRequestId, tuple[float, ShowOutcome]]
    _tombstones: set[ShowRequestId]
    __slots__ = ("_clock", "_nonce", "_pending", "_recorded", "_tombstones")

    def __new__(cls, clock: Callable[[], float]) -> Self:
        self = super().__new__(cls)
        self._clock = clock
        self._nonce = ""
        self._pending = set()
        self._recorded = {}
        self._tombstones = set()
        return self

    def admit(self, request: ShowRequestId) -> bool:
        """Take ``request`` as pending, or refuse it because it was answered unknown.

        A nonce other than the one held is a restarted owner process: everything
        recorded under the old one goes before the new request is admitted.
        """
        self._follow(request)
        if request in self._tombstones:
            return False
        self._pending.add(request)
        return True

    def still_pending(self, request: ShowRequestId) -> bool:
        """Return whether ``request`` may still be applied: nobody dropped it."""
        return request in self._pending

    def applied(self, request: ShowRequestId, generation: FrameGeneration) -> None:
        """Record that ``request`` installed ``generation``."""
        self._settle(
            request, ShowOutcome(outcome="applied", frame_generation=generation)
        )

    def dropped(self, request: ShowRequestId) -> None:
        """Record that ``request`` was never applied, and never will be."""
        self._settle(request, ShowOutcome(outcome="dropped"))

    def resolve(
        self, request: ShowRequestId, kept: tuple[KeptFrame, ...]
    ) -> ShowOutcome:
        """Answer what became of ``request``, finally, and forget the record.

        A request still pending is dropped, so it can never be applied late. One
        with no record is ``unknown`` and becomes a tombstone: the Hub cannot tell
        an outcome it evicted from a request it never saw.
        """
        self._follow(request)
        self._expire()
        if request in self._pending:
            self._pending.discard(request)
            return ShowOutcome(outcome="dropped")
        recorded = self._recorded.pop(request, None)
        if recorded is not None:
            return recorded[1]
        self._tombstones.add(request)
        return ShowOutcome(outcome="unknown", kept_frames=kept)

    def _follow(self, request: ShowRequestId) -> None:
        """Forget everything held under another nonce: that owner process is gone."""
        if request.nonce != self._nonce:
            self._nonce = request.nonce
            self._pending.clear()
            self._recorded.clear()
            self._tombstones.clear()

    def _settle(self, request: ShowRequestId, outcome: ShowOutcome) -> None:
        """Replace ``request``'s pending state with its outcome, within the bounds."""
        self._pending.discard(request)
        self._recorded[request] = (self._clock(), outcome)
        self._expire()
        for oldest in list(self._recorded)[: -self.RETAINED]:
            del self._recorded[oldest]

    def _expire(self) -> None:
        """Forget outcomes older than :data:`RETAINED_SECONDS`."""
        cutoff = self._clock() - self.RETAINED_SECONDS
        stale = [rid for rid, (at, _) in self._recorded.items() if at <= cutoff]
        for request in stale:
            del self._recorded[request]
