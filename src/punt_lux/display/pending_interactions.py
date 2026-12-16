"""PendingInteractions — hold display interactions across a brief Hub dropout.

When the display's connection to the Hub drops, the display keeps rendering but
has no one to forward a click to. Dropping those interactions is what made a
transient disconnect feel like "selection stopped working": the clicks fired
display-side and vanished. This buffer holds them so a reconnect within the bound
(the Hub's keepalive re-establishes the connection) delivers the clicks in order.

Each held interaction keeps the time it was first held, so the age bound is
re-checked every flush -- even one a stalled frame delays past the bound. An
interaction that ages out (or is pushed past the count cap) leaves as an
``Evictions``, which names the ones the caller must compensate: an optimistic
modal dismiss is reverted so the display returns to Hub truth, while an eviction
a newer gesture of the same kind supersedes is left alone. Delivery removes a
delivered prefix and leaves the rest held, their original ages intact, for the
next frame.
"""

from __future__ import annotations

import logging
from collections import deque
from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.evictions import Evictions
from punt_lux.kernel.connection_timing import CONNECTION_TIMING

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from punt_lux.display.replica.retired_elements import (
        RetiredCause,
        RetiredElements,
    )
    from punt_lux.wire.model import RemoteEventHandlerInvocation

logger = logging.getLogger(__name__)

__all__ = ["DEFAULT_MAX_AGE", "DEFAULT_MAX_COUNT", "PendingInteractions"]

# Hold a click at least as long as the keepalive's worst-case reconnect (derived
# in connection_timing from the keepalive timing, so the two cannot drift apart)
# rather than compensating it away one tick before the reconnect that delivers it.
DEFAULT_MAX_AGE = CONNECTION_TIMING.interaction_max_age
# A cap on held interactions so a user clicking a disconnected display cannot grow
# the buffer without bound; the oldest are evicted (and compensated) first.
DEFAULT_MAX_COUNT = 128


@final
@dataclass(frozen=True, slots=True)
class _Held:
    """One buffered interaction and the monotonic time it was first held."""

    event: RemoteEventHandlerInvocation
    held_at: float


@final
class PendingInteractions:
    """A bounded FIFO of interactions awaiting delivery to the Hub.

    ``admit`` adds this frame's interactions; ``expire`` evicts the ones that
    aged or overflowed past the bound (the caller compensates what it names); a
    delivery attempt reads ``pending_events`` and then ``discard_delivered``
    removes the ones that landed, leaving the rest held -- with their original
    ages -- for the next frame. Ages are held per event, so a stalled frame
    cannot make an entry immortal: the very next ``expire`` re-checks it.
    """

    _events: deque[_Held]
    _max_age: float
    _max_count: int
    __slots__ = ("_events", "_max_age", "_max_count")

    def __new__(
        cls,
        max_age: float = DEFAULT_MAX_AGE,
        max_count: int = DEFAULT_MAX_COUNT,
    ) -> Self:
        self = super().__new__(cls)
        self._events = deque()
        self._max_age = max_age
        self._max_count = max_count
        return self

    def __len__(self) -> int:
        return len(self._events)

    @property
    def is_empty(self) -> bool:
        """Whether nothing is currently held."""
        return not self._events

    def admit(self, new: Iterable[RemoteEventHandlerInvocation], now: float) -> None:
        """Append this frame's interactions, each stamped with the time held."""
        self._events.extend(_Held(event, now) for event in new)

    def expire(self, now: float) -> Evictions:
        """Drop expired or excess interactions and preserve the rest."""
        lost = self._evict_aged(now)
        lost.extend(self._evict_overflow())
        evicted = Evictions.of(lost, self.pending_events())
        evicted.log_undeliverable(self._max_age)
        return evicted

    def pending_events(self) -> list[RemoteEventHandlerInvocation]:
        """Return the held interactions in order, for a delivery attempt."""
        return [pending.event for pending in self._events]

    def discard_delivered(
        self, delivered: Iterable[RemoteEventHandlerInvocation]
    ) -> None:
        """Drop delivered events by identity; a mid-stream deferred one survives."""
        consumed = {id(event) for event in delivered}
        self._discard(lambda event: id(event) in consumed)

    def evict_all(self) -> Evictions:
        """Discard all held interactions so none can target a cleared display."""
        evicted = Evictions.of((held.event for held in self._events), ())
        self._events.clear()
        return evicted

    def compensate_dropped(
        self, dropped: Iterable[RemoteEventHandlerInvocation]
    ) -> Evictions:
        """Split ``dropped`` against pending; call after ``discard_delivered``."""
        return Evictions.of(dropped, (held.event for held in self._events))

    def discard_elements(self, retired: RetiredElements) -> Evictions:
        """Remove held interactions targeting a now-removed element.

        A held click for an element a scene replacement dropped would deliver
        against UI that no longer exists; the caller compensates what comes back.
        Order among the survivors is preserved.
        """
        return self._discard(retired.covers)

    def drain_elements(
        self, queued: Iterable[RemoteEventHandlerInvocation], retired: RetiredElements
    ) -> tuple[list[RemoteEventHandlerInvocation], Evictions]:
        """Remove a gone element's interactions from the frame queue and the buffer.

        Returns the queued interactions that survive and the ``Evictions`` of every
        one removed from either place, split against what is still outstanding, so
        a queued toggle is compensated like a held one. The held ones are older
        than the queued, so they come first.
        """
        kept, gone = retired.partition(queued)
        held = self.discard_elements(retired)
        evicted = Evictions.of((*held.lost, *gone), (*self.pending_events(), *kept))
        self._log_drained(len(evicted.lost), retired.cause)
        return kept, evicted

    @staticmethod
    def _log_drained(count: int, cause: RetiredCause) -> None:
        """Log how many interactions a retirement discarded and why, never which."""
        if count:
            logger.warning("discarded %d interaction(s): cause=%s", count, cause)

    def _discard(
        self, matches: Callable[[RemoteEventHandlerInvocation], bool]
    ) -> Evictions:
        """Remove every held interaction ``matches`` selects, keeping the rest in order.

        The removal is written once so every discard keeps the survivors in order.
        """
        removed = [p.event for p in self._events if matches(p.event)]
        self._events = deque(p for p in self._events if not matches(p.event))
        return Evictions.of(removed, self.pending_events())

    def _evict_aged(self, now: float) -> list[RemoteEventHandlerInvocation]:
        """Remove and return interactions held past ``max_age`` (oldest first)."""
        evicted: list[RemoteEventHandlerInvocation] = []
        while self._events and now - self._events[0].held_at > self._max_age:
            evicted.append(self._events.popleft().event)
        return evicted

    def _evict_overflow(self) -> list[RemoteEventHandlerInvocation]:
        """Remove and return the oldest interactions beyond ``max_count``."""
        evicted: list[RemoteEventHandlerInvocation] = []
        while len(self._events) > self._max_count:
            evicted.append(self._events.popleft().event)
        return evicted
