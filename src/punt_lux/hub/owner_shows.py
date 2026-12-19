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

from punt_lux.hub.show_answered_error import ShowAnsweredError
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

    def recording(
        self, request: ShowRequestId, apply: Callable[[], FrameGeneration]
    ) -> FrameGeneration:
        """Run ``apply`` for ``request`` and record that it installed what it did.

        The request is pending while ``apply`` runs, and stays so if it raises:
        pending is what :meth:`resolve` reads as ``dropped``. A nonce other than the
        one held is a restarted owner process, so everything held for the old one
        goes first.

        Raises:
            ShowAnsweredError: ``request`` was answered unknown; ``apply`` never runs.
        """
        self._follow(request)
        if request in self._tombstones:
            raise ShowAnsweredError
        self._pending.add(request)
        generation = apply()
        self._settle(
            request, ShowOutcome(outcome="applied", frame_generation=generation)
        )
        return generation

    def refused(self, request: ShowRequestId) -> None:
        """Record that ``request`` was refused before anything was applied.

        A request already answered unknown stays refused instead of becoming
        ``dropped``: that answer is final.
        """
        self._follow(request)
        if request not in self._tombstones:
            self._recorded[request] = (self._clock(), ShowOutcome(outcome="dropped"))
            self._expire()

    def resolve(
        self, request: ShowRequestId, kept: tuple[KeptFrame, ...]
    ) -> ShowOutcome:
        """Answer what became of ``request``, finally, and forget the record.

        A request still pending was refused, or never finished: it is dropped. One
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

    def _expire(self) -> None:
        """Keep the newest :data:`RETAINED` outcomes younger than the retention age."""
        cutoff = self._clock() - self.RETAINED_SECONDS
        live = [item for item in self._recorded.items() if item[1][0] > cutoff]
        self._recorded = dict(live[-self.RETAINED :])
