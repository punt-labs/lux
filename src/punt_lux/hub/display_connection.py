"""DisplayConnection -- which dial is current, and every write onto it.

The connection dials the display and says which :class:`DialGeneration` is current,
together with the :class:`~punt_lux.hub.reader_slot.ReaderSlot` that says who
reads it; the generation owns its socket, its writes, its reader's bytes and the replies
it is owed, and reports its own breakage back through :meth:`retire`. A state lock,
distinct from every generation's socket lock, guards the published dial and is held
only for a field update, never across a dial, a write or a close.

No one ends a dial by capturing it. An end *records* its cause (a display or
unresponsive end) or *requests* the Hub's (a Hub end records nothing, since the display
may have died already), and then asks for the dial to be settled: the holder of the
dial's reader slot, which has read what the socket held, drains it, fixes the cause and
takes its ledger. The one door to that capture is private to the connection and handed
to the slot alone, so a settle is the reader's and no flag can lend it to anyone else,
save the three undrained captures the design accepts: the bound's, by a refused asker
once :data:`~punt_lux.hub.bounded_ask.SETTLE_BOUND` has passed; the holder's own
late capture, when a writer held the socket past the ceiling and its drain could not
be made (``s2lat``); and ``Settler.end_stream``'s, for a stream that cannot be read
past. Every capture is
guarded by "this dial is still current", so a reader or a waiter that outlived a redial
can settle its own dial without touching the new one. The connection also holds the
suspects dials leave behind (the
:class:`~punt_lux.hub.suspect_book.SuspectBook`) and the deaths not yet charged,
whose queue it hands out once.

The link's typed calls, the reader and the request waits are clients of it and
share no socket state of their own.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, Self, final

from punt_lux.hub.death_queue import StallBook
from punt_lux.hub.dial_generation import DialEnds, DialGeneration
from punt_lux.hub.display_not_connected import DisplayNotConnectedError
from punt_lux.hub.reader_slot import ReaderSlot
from punt_lux.hub.settle_errors import UnendedDialError
from punt_lux.hub.suspect_book import SuspectBook

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.hub.connection_closed import RetireCause
    from punt_lux.hub.death_queue import DeathQueue
    from punt_lux.hub.dial_ref import DialRef
    from punt_lux.hub.display_dialer import DisplayDialer
    from punt_lux.wire.model import ReadyMessage

__all__ = ["DisplayConnection"]


@dataclass(frozen=True, slots=True)
class _Published:
    """A dial and who reads it: made together, current together, gone together."""

    generation: DialGeneration
    slot: ReaderSlot


@final
class DisplayConnection:
    """The current dial to the display: dialed on open, retired on close."""

    _dialer: DisplayDialer
    _connect_timeout: float
    _state_lock: threading.Lock
    # None = not connected. The generation holds the socket, its endpoint and its
    # ready message; the slot says who reads it: one handshake's result, coming and
    # going together.
    _current: _Published | None
    # The last dial to end, kept after it is gone: a caller that finds no dial learns
    # from it whether the display or the Hub ended it. None until the first
    # retirement, which is what "never opened" means.
    _last: DialGeneration | None
    # The scenes earlier dials left behind, and the deaths nobody has charged yet.
    _suspects: SuspectBook
    _stalls: StallBook  # the dials given up as silent and not yet judged
    # Asked, when a dial is ended by someone who may not settle it, to see that the
    # holder of its reader slot does; supplied by whatever owns the readers.
    _ask_settle: Callable[[DialGeneration, RetireCause], None]
    __slots__ = (
        "_ask_settle",
        "_connect_timeout",
        "_current",
        "_dialer",
        "_last",
        "_stalls",
        "_state_lock",
        "_suspects",
    )

    def __new__(
        cls,
        dialer: DisplayDialer,
        connect_timeout: float,
        *,
        ask_settle: Callable[[DialGeneration, RetireCause], None],
    ) -> Self:
        self = super().__new__(cls)
        self._dialer = dialer
        self._connect_timeout = connect_timeout
        self._state_lock = threading.Lock()
        self._current = None
        self._last = None
        self._suspects = SuspectBook()
        self._stalls = StallBook()
        self._ask_settle = ask_settle
        return self

    @property
    def is_open(self) -> bool:
        """Whether a dial is currently held."""
        with self._state_lock:
            return self._current is not None

    @property
    def has_reader(self) -> bool:
        """Whether the current dial has a listener thread started on it."""
        with self._state_lock:
            return self._current is not None and self._current.slot.has_listener

    def reading(self, generation: DialGeneration) -> ReaderSlot | None:
        """Who reads ``generation``, if it is still the current dial; else ``None``.

        The slot is built with the dial and published with it, so it names the one
        reader a dial's socket may have: nobody, its listener thread, or one
        caller's inline wait. A dial that is no longer current has been settled and
        is read by no one, so it has no slot to lend. Returning the slot takes
        nothing: claiming or waiting on it is the caller's, never under the state
        lock.
        """
        with self._state_lock:
            published = self._current
        if published is not None and published.generation is generation:
            return published.slot
        return None

    def require_reading(self) -> tuple[DialGeneration, ReaderSlot]:
        """Read the current dial and its slot together, raising if none is open.

        The error is the one :meth:`require` raises. One lock hold names both, so a
        redial cannot come between asking for the dial and asking who reads it.
        """
        with self._state_lock:
            published = self._current
            last = self._last
        if published is not None:
            return published.generation, published.slot
        raise self._why_none(last)

    @property
    def ready(self) -> ReadyMessage | None:
        """The ``ReadyMessage`` the handshake received, or ``None`` if not open."""
        with self._state_lock:
            held = self._current
        return None if held is None else held.generation.ready

    @property
    def endpoint(self) -> str:
        """The label of the display this is open to, for logs only.

        ``"not connected"`` is a placeholder for a closed connection, never a
        value to compare or parse.
        """
        with self._state_lock:
            held = self._current
        return "not connected" if held is None else held.generation.endpoint

    def open(self) -> None:
        """Dial the display and complete the handshake; a no-op if already open.

        The dial runs outside the state lock. Raises
        :class:`DisplayNotConnectedError` if the display cannot be reached or the
        handshake fails.
        """
        self._dial("none")

    # PY-TS-14 OK: None is the connection's own connect timeout.
    def open_listening(
        self, connect_timeout: float | None = None
    ) -> DialGeneration | None:
        """Dial the display, the new dial born holding the listener's reader slot.

        Returns the dial this call made, or ``None`` if the connection was already
        open (no dial was made). The listener never has to wait for a dial born
        this way; the caller starts it on the generation returned, never on
        whatever is current by then. ``connect_timeout`` bounds this dial only.
        """
        return self._dial("listener", connect_timeout)

    def close(self) -> None:
        """Retire the current dial, if any: the Hub's own deliberate close."""
        with self._state_lock:
            held = self._current
        if held is not None:
            self.retire(held.generation, cause="hub")

    def retire(self, generation: DialGeneration, *, cause: RetireCause) -> bool:
        """End ``generation``, unless it is no longer current; whether this call did.

        Records the cause (first wins) for a display or unresponsive end, and only
        *requests* the Hub's, which records none. Either way the dial refuses writes
        and fails its waiters at once, and then the settle is asked for: it is the
        holder of the dial's reader slot that drains the socket, fixes the cause and
        takes the ledger, never this call. Returns whether this call recorded the end
        or made the request first.
        """
        # One hold, so no settle can queue the death before the stall is listed.
        with self._state_lock:
            if self._current is None or self._current.generation is not generation:
                return False
            won = self._record_end(generation, cause)
        self._ask_settle(generation, cause)
        return won

    def _end_by_writer(self, generation: DialGeneration, cause: RetireCause) -> bool:
        """End ``generation`` for a failed write; whether the write's cause stands.

        The record refuses, in one step with its own check, when a cause stands or the
        Hub has asked; the settle is asked for in every case.
        """
        with self._state_lock:
            if self._current is None or self._current.generation is not generation:
                return False
            won = generation.end_by_writer(cause)
            self._note_stall(generation, cause, won=won)
        # The settle is asked with the cause that stands, not the writer's own when it
        # lost: a Hub request pending is the Hub's end, and nothing may record over it.
        standing = cause if won else generation.closing
        if standing is None:
            msg = "a write lost to an end that no one recorded or asked for"
            raise UnendedDialError(msg)
        self._ask_settle(generation, standing)
        return won

    def _record_end(self, generation: DialGeneration, cause: RetireCause) -> bool:
        """Record or request ``generation``'s end; the state lock is held."""
        if cause == "hub":
            return generation.request_hub()
        won = generation.end(cause)
        self._note_stall(generation, cause, won=won)
        return won

    def _note_stall(
        self, generation: DialGeneration, cause: RetireCause, *, won: bool
    ) -> None:
        """List a dial this end gave up as silent; the state lock is held."""
        if won and cause == "unresponsive":
            self._stalls.note(generation.ref)

    def take_deaths(self) -> DeathQueue:
        """Hand over the queue of deaths not yet charged, once: its holder charges.

        Raises ``ValueError`` on a second ask, so no second part of the Hub can take
        a death out from under the charger.
        """
        deaths = self._suspects.hand_over()
        deaths.hold_for(self._stalls)
        return deaths

    def forgive(self, dial: DialRef) -> None:
        """Withdraw the death an unresponsive ``dial`` left: it is not to be charged."""
        with self._state_lock:
            self._suspects.forgive(dial.connection_id)

    def _capture(self, generation: DialGeneration, cause: RetireCause) -> bool:
        """Take ``generation``'s ledger and make it not current; whether this did.

        The one door a settle goes through, handed to the dial's reader slot and to
        nothing else. Atomic with the dial's publication: no interleaving closes a
        dial made after the check. ``cause`` is the one that stands: the settler fixed
        it before it came (a drain's decision, or for an undrained capture the cause
        the dial already recorded, never the caller's own when another had recorded).
        """
        is_ours = False
        try:
            with self._state_lock:
                if self._current is None or self._current.generation is not generation:
                    return False
                self._current = None
                self._last = generation
                is_ours = True
                settlement = generation.mark_closed(cause)
                blamed = self._suspects.drop_unread(
                    settlement, generation.process, self._stalls.accepted
                )
                self._suspects.settle(
                    blamed,
                    generation.endpoint,
                    generation.connection_id,
                    generation.process,
                )
        finally:
            # Whatever the bookkeeping did, the socket is released once the dial is
            # no longer current: a writer blocked in a send is woken only by this.
            if is_ours:
                generation.shut()
        return True

    def _forget_killed_suspects(self) -> None:
        """Forget the suspects and the stall if their Display is down.

        Asked as the next dial is published, when every dial to the killed Display has
        settled; the state lock is held.
        """
        if self._stalls.take_killed():
            self._suspects.display_down()

    def _dial(
        self,
        reader: Literal["none", "listener"],
        # PY-TS-14 OK: None is the connection's own connect timeout.
        connect_timeout: float | None = None,
    ) -> DialGeneration | None:
        """Dial and publish a generation with ``reader``; ``None`` if already open."""
        if self.is_open:
            return None
        dialed = self._dialer.dial(  # a failure is the dialer's
            self._connect_timeout if connect_timeout is None else connect_timeout
        )
        fresh = DialGeneration(
            dialed,
            DialEnds(
                retire=lambda generation, cause: self.retire(generation, cause=cause),
                by_writer=self._end_by_writer,
                content_accepted=self._stalls.content_accepted,
            ),
        )
        # Born holding the listener slot when asked: nobody else has seen this dial
        # yet, so no inline read can be in flight when the listener claims it.
        slot = ReaderSlot(reader, fresh, self._capture)
        with self._state_lock:
            if self._current is None:
                self._forget_killed_suspects()
                self._current = _Published(fresh, slot)
                return fresh
        fresh.shut()  # another caller dialed first; theirs stays
        return None

    def require(self) -> DialGeneration:
        """Return the current dial, or raise the error that says why there is none.

        The error carries who ended the last dial: :class:`ConnectionClosedError`
        when the display did, :class:`UnresponsiveError` when the Hub gave up on its
        silence, :class:`HubRetiredError` when the Hub ended it by its own policy
        (the display is not at fault), and :class:`DisplayNotConnectedError` when no
        dial was ever made.
        """
        return self.require_reading()[0]

    @staticmethod
    def _why_none(last: DialGeneration | None) -> Exception:
        """Build an error explaining why no dial is current."""
        if last is None:
            msg = "Not connected -- open() the display connection first"
            return DisplayNotConnectedError(msg)  # nothing was ever dialed
        return last.closed_error()
