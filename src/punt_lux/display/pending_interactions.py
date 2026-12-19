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
from operator import attrgetter
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.evictions import Evictions
from punt_lux.display.held_interaction import HeldInteraction
from punt_lux.kernel.connection_timing import CONNECTION_TIMING

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from punt_lux.display.connection.delivery_report import (
        Delivery,
        InteractionOutcome,
    )
    from punt_lux.display.fate import Fate
    from punt_lux.display.replica.retired_elements import (
        RetiredCause,
        RetiredElements,
    )
    from punt_lux.wire.model import RemoteEventHandlerInvocation

logger = logging.getLogger(__name__)

__all__ = [
    "DEFAULT_MAX_AGE",
    "DEFAULT_MAX_COUNT",
    "PendingInteractions",
]

# Hold a click at least as long as the keepalive's worst-case reconnect (derived
# in connection_timing from the keepalive timing, so the two cannot drift apart)
# rather than compensating it away one tick before the reconnect that delivers it.
DEFAULT_MAX_AGE = CONNECTION_TIMING.interaction_max_age
# A cap on held interactions so a user clicking a disconnected display cannot grow
# the buffer without bound; the oldest are evicted (and compensated) first.
DEFAULT_MAX_COUNT = 128
# How long an interaction the connection could not take waits before it is offered
# again, so a full or absent connection does not turn every wake into a retry.
_RETRY_AFTER = 0.25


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

    _events: deque[HeldInteraction]
    _max_age: float
    _max_count: int
    _retry_after: float
    _next_key: int
    __slots__ = ("_events", "_max_age", "_max_count", "_next_key", "_retry_after")

    def __new__(
        cls,
        max_age: float = DEFAULT_MAX_AGE,
        max_count: int = DEFAULT_MAX_COUNT,
        retry_after: float = _RETRY_AFTER,
    ) -> Self:
        self = super().__new__(cls)
        self._events = deque()
        self._max_age = max_age
        self._max_count = max_count
        self._retry_after = retry_after
        self._next_key = 0
        return self

    def __len__(self) -> int:
        return len(self._events)

    @property
    def is_empty(self) -> bool:
        """Whether nothing is currently held."""
        return not self._events

    def admit(self, new: Iterable[RemoteEventHandlerInvocation], now: float) -> None:
        """Append this frame's interactions, each stamped with the time held."""
        for event in new:
            self._events.append(HeldInteraction(self._next_key, event, now))
            self._next_key += 1

    def offerable(self, now: float) -> list[HeldInteraction]:
        """Return the held interactions to offer the connection thread, in order."""
        return [held for held in self._events if held.is_offerable(now)]

    def mark_in_flight(self, keys: Iterable[int]) -> None:
        """Record that the connection thread now has the interactions named."""
        offered = set(keys)
        for held in self._events:
            if held.key in offered:
                held.put_in_flight()

    def settle(self, outcomes: Iterable[InteractionOutcome], now: float) -> Evictions:
        """Apply the connection thread's report; return what the Hub never gets.

        ``sent`` leaves the buffer. ``dropped`` (no Hub to send to) leaves it too
        and comes back as an eviction the caller compensates. ``deferred`` and
        ``refused`` stay held and are offered again after the backoff. An outcome
        for a key no longer held is ignored.
        """
        fates = self._apply(outcomes, now + self._retry_after)
        return Evictions.of(self._leave(fates), (h.event for h in self._events))

    def _apply(
        self, outcomes: Iterable[InteractionOutcome], retry_at: float
    ) -> dict[int, Fate]:
        """Tell each reported interaction its outcome; return its fate by key."""
        reported: dict[int, Delivery] = {o.key: o.delivery for o in outcomes}
        return {
            h.key: h.apply(reported[h.key], retry_at)
            for h in self._events
            if h.key in reported
        }

    def _leave(self, fates: dict[int, Fate]) -> list[RemoteEventHandlerInvocation]:
        """Remove the interactions whose stay ended; return those never delivered."""
        leaving = [h for h in self._events if fates.get(h.key, "held") != "held"]
        dropped = [h.event for h in leaving if fates[h.key] == "dropped"]
        self._remove(leaving)
        return dropped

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
        """Discard the queued interactions so none can target a cleared display."""
        return self._evicted(list(self._events))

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
        """Remove every queued interaction ``matches`` selects, keeping the rest.

        The removal is written once so every discard keeps the survivors in order.
        """
        return self._evicted([h for h in self._events if matches(h.event)])

    def _evicted(self, doomed: list[HeldInteraction]) -> Evictions:
        removed = self._remove(doomed)
        return Evictions.of(removed, self.pending_events())

    def _remove(
        self, doomed: list[HeldInteraction]
    ) -> list[RemoteEventHandlerInvocation]:
        """Remove and return the queued interactions among ``doomed``.

        An interaction in flight is out of the render thread's hands and stays.
        """
        queued = [h for h in doomed if not h.is_in_flight]
        self._events = deque(h for h in self._events if h not in queued)
        return list(map(attrgetter("event"), queued))

    def _evict_aged(self, now: float) -> list[RemoteEventHandlerInvocation]:
        """Remove and return queued interactions held past ``max_age``."""
        return self._remove(
            [h for h in self._events if now - h.held_at > self._max_age]
        )

    def _evict_overflow(self) -> list[RemoteEventHandlerInvocation]:
        """Remove and return the oldest queued interactions beyond ``max_count``."""
        excess = len(self._events) - self._max_count
        queued = [h for h in self._events if not h.is_in_flight]
        return self._remove(queued[: max(excess, 0)])
