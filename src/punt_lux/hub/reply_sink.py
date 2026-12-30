"""ReplySink -- what one dial is owed by the display, and who is waiting for it.

A reply carries no request id. It is matched to its request by what the wire does
carry: a pong by the ``ts`` of the ping in flight, an accept by the ``seq`` of the
frame at the head of the accept ledger, a query response by being the one query in
flight. Every frame written to the dial is numbered and enters the ledger; the display
answers it with ``accepted`` once it has read and decoded it, or ``rejected`` with a
reason. An accept settles the ledger, and two callers wait on it: a drain waits for
the ledger to empty (:meth:`~ReplySink.expect_drained`), and a writer waits for room
while the ledger is full (:meth:`~ReplySink.wait_for_room`). No scene write waits for
its own accept. The sink holds what a caller is waiting for and the frames still
unanswered, so it is bounded by :data:`~punt_lux.hub.accept_ledger.MAX_UNACCEPTED`, not
by the replies received.

What the display owes is known exactly: the ledger is entered under the socket lock
before the reader can see the matching bytes, and a query that gives up retires its
dial. So an accept that is not the head of the ledger, or a query response with none in
flight, is not a late arrival but a stream that has skewed, and ends the dial like any
other out-of-order reply. A late pong is the one legitimate stray: a ping that timed
out keeps its dial, and the pong is dropped by its ``ts``.

One sink belongs to one generation (:class:`~punt_lux.hub.dial_generation.
DialGeneration`) and goes with it. A dial's end has three steps, and they are separate:

1. A display or unresponsive end is *recorded* (:meth:`~ReplySink.end`): the first
   cause wins. A Hub end is only *requested* (:meth:`~ReplySink.request_hub`) and
   records nothing, since the display may have died already and the Hub cannot tell
   until its reader has looked. Either way writes are refused and every waiter fails
   at once, but the ledger is left alone and an accept is still applied: the display
   sent it before the dial ended, so it is evidence that the frame was read.
2. :meth:`~ReplySink.decide` fixes the cause once the dial's reader has read to the
   point where it would block: the end of file it saw is the display's, else a Hub
   request is the Hub's, else the cause recorded stands.
3. :meth:`~ReplySink.capture` takes the ledger, the frames the display still owed.
   After it nothing is delivered, and whoever waits to see the dial settled is woken.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.accept_ledger import AcceptLedger, Unaccepted
from punt_lux.hub.connection_closed import ConnectionClosedError
from punt_lux.hub.dial_end import DialEnd
from punt_lux.hub.owned_condition import OwnedCondition
from punt_lux.hub.reply_waiters import ReplyWaiters
from punt_lux.hub.settlement import Settlement
from punt_lux.wire.model import (
    AcceptedMessage,
    PongMessage,
    QueryResponse,
    RejectedMessage,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.hub.connection_closed import RetireCause
    from punt_lux.hub.pending import Pending
    from punt_lux.wire.model import Message

logger = logging.getLogger(__name__)

__all__ = ["REPLY_TYPES", "ReplySink"]

REPLY_TYPES = (AcceptedMessage, RejectedMessage, PongMessage, QueryResponse)

# The frames that carry content: the opening frames and queries prove no progress.
_CONTENT_KINDS = frozenset({"scene", "menu", "callback_menu"})
# How often a writer waiting for room re-checks that the dial has not gone silent.
_ROOM_POLL_SECONDS = 0.05


@final
class ReplySink:
    """The replies one dial is owed: accepts in write order, a ping, a query."""

    _cond: OwnedCondition
    _ledger: AcceptLedger  # frames written and not yet answered, in wire order
    _waiters: ReplyWaiters  # what callers wait on, under this sink's lock
    _end: DialEnd  # the first cause recorded, and the Hub's request
    _captured: bool  # the ledger has been taken
    _accepted: bool  # a scene's accept was applied on this dial
    _on_content: Callable[[], None]  # told of each content frame accepted
    __slots__ = (
        "_accepted",
        "_captured",
        "_cond",
        "_end",
        "_ledger",
        "_on_content",
        "_waiters",
    )

    def __new__(cls, on_content: Callable[[], None] = lambda: None) -> Self:
        self = super().__new__(cls)
        self._on_content = on_content
        # A lock that cannot be re-entered: ReplyWaiters never takes it twice, and a
        # re-entry would be a deadlock a test catches, not a hidden dependence.
        self._cond = OwnedCondition()
        self._ledger = AcceptLedger()
        self._end = DialEnd()
        self._waiters = ReplyWaiters(self._cond, self._end)
        self._captured = False
        self._accepted = False
        return self

    @property
    # PY-TS-14 OK: None until a cause is recorded or decided: the dial may be open.
    def ended(self) -> RetireCause | None:
        """The first cause recorded for the dial's end; ``None`` while none is."""
        with self._cond:
            return self._end.cause

    @property
    # PY-TS-14 OK: None while nothing is ending the dial: no cause, no Hub request.
    def closing(self) -> RetireCause | None:
        """Who is ending the dial: the recorded cause, else ``hub`` once it asked.

        What a refused write or a failed waiter reports: not a decided cause.
        """
        with self._cond:
            return self._end.closing

    @property
    def captured(self) -> bool:
        """Whether the ledger has been taken: nothing more is delivered."""
        with self._cond:
            return self._captured

    @property
    def unaccepted(self) -> int:
        """How many frames the display has not yet answered: the bound on the sink."""
        with self._cond:
            return len(self._ledger)

    @property
    def owed_since(self) -> float:
        """When the oldest unanswered frame was written; ``-inf`` while none is.

        Read without the lock: it is judged from inside :meth:`is_stuck`, which
        holds it.
        """
        return self._ledger.owed_since

    def enter(self, entry: Unaccepted) -> None:
        """Record a frame written to the display, in wire order.

        The bytes are on the wire, so the frame is owed whatever the end state: a Hub
        request or a recorded cause does not refuse it. Only a captured dial does,
        its ledger having been taken: the frame is then not recorded and the writer
        reports the failure.
        """
        with self._cond:
            if self._captured:
                msg = "the display connection closed before the frame was recorded"
                raise ConnectionClosedError(msg)
            self._ledger.enter(entry)

    def wait_for_room(self, is_silent: Callable[[], bool]) -> bool:
        """Wait until the ledger has room for another frame; ``False`` if stuck.

        Returns at once when the dial is ending or captured: the write that follows
        is refused for that reason. Otherwise the wait runs while the display answers,
        and ends ``False`` the moment the ledger is full and ``is_silent`` says no
        byte has moved for ``D``. Holds only this sink's lock, released while it waits,
        so the dial's reader, which needs the socket lock the writer has not yet
        taken, is never blocked behind it.
        """
        with self._cond:
            while not self._cond.wait_for(self._can_write, _ROOM_POLL_SECONDS):
                if is_silent():
                    return False
            return True

    def is_stuck(self, is_silent: Callable[[], bool]) -> bool:
        """Whether frames are unanswered and the dial has been silent for ``D``."""
        with self._cond:
            return bool(self._ledger) and is_silent()

    def expect_pong(self, ts: float) -> Pending[float, PongMessage]:
        """Record the ping in flight; only a pong echoing ``ts`` answers it."""
        return self._waiters.expect_pong(ts)

    def expect_query(self) -> Pending[None, QueryResponse]:
        """Record the query in flight; the next query response answers it."""
        return self._waiters.expect_query()

    # PY-TS-14 OK: None is a ledger already empty: there is nothing to wait for.
    def expect_drained(self) -> Pending[None, AcceptedMessage] | None:
        """Record a wait for the ledger to empty; ``None`` if nothing is owed already.

        The accept that empties the ledger answers it: the display has then read
        every frame written to this dial.
        """
        with self._cond:
            return self._waiters.expect_drained_locked(owed=bool(self._ledger))

    # PY-TS-14 OK: None is the timeout; an end of the dial raises instead.
    def await_reply[R: Message](
        self, pending: Pending[object, R], timeout: float
    ) -> R | None:
        """Wait up to ``timeout`` for ``pending``'s reply, taking it; or ``None``.

        Raises :class:`ConnectionClosedError` the moment the dial is ended.
        """
        return self._waiters.await_reply(pending, timeout)

    def await_captured(self, timeout: float) -> bool:
        """Wait up to ``timeout`` for the ledger to be taken; whether it was.

        Holds nothing but the sink's own lock, and releases it while it waits.
        """
        with self._cond:
            return self._cond.wait_for(lambda: self._captured, max(timeout, 0.0))

    def answered(self, pending: Pending[object, Message]) -> bool:
        """Whether ``pending``'s reply has arrived and is waiting to be taken."""
        return self._waiters.answered(pending)

    def abandon(self, pending: Pending[object, Message]) -> None:
        """Stop waiting for ``pending``: a late reply is dropped, never kept."""
        self._waiters.abandon(pending)

    def deliver(self, msg: Message) -> None:
        """Hand an arrived reply to the request it answers.

        An accept or a rejection is applied until the ledger is captured; a pong or a
        query response is parked for nobody once the dial is ending. A captured sink
        takes nothing. Raises :class:`ReplyOutOfOrderError` for an accept, a
        rejection or a query response that matches nothing owed.
        """
        with self._cond:
            if self._captured:
                return
            if isinstance(msg, AcceptedMessage):
                self._deliver_accept(msg)
            elif isinstance(msg, RejectedMessage):
                self._deliver_rejection(msg)
            else:
                self._deliver_reply(msg)
            self._cond.notify_all()

    def _deliver_reply(self, msg: Message) -> None:
        """Park a pong or a query response for its waiter, unless the Hub is closing."""
        if self._end.closing is not None:
            return
        if isinstance(msg, PongMessage):
            self._waiters.deliver_pong_locked(msg)
        elif isinstance(msg, QueryResponse):
            self._waiters.deliver_query_locked(msg)

    def end(self, cause: RetireCause) -> bool:
        """Record who ended the dial, and fail every waiter; whether this call did.

        The first cause stands. The ledger is untouched and an accept still applies, so
        the dial's reader can read what the display sent before the ledger is taken.
        """
        with self._cond:
            if not self._end.record(cause):
                return False
            self._waiters.fail_all_locked()
            return True

    def end_by_writer(self, cause: RetireCause) -> bool:
        """Record ``cause`` for a failed write, unless the dial is already ending.

        One step under the sink's lock: nothing is recorded when a cause stands or the
        Hub has asked, and waiters fail when it records. Whether this call recorded.
        """
        with self._cond:
            if not self._end.record_unless_closing(cause):
                return False
            self._waiters.fail_all_locked()
            return True

    def request_hub(self) -> bool:
        """Ask for the Hub's end: refuse writes and fail every waiter; no cause.

        Whether this call asked first. No cause is recorded: a display that died
        first is the display's end, which only :meth:`decide` can tell.
        """
        with self._cond:
            if not self._end.ask_hub():
                return False
            self._waiters.fail_all_locked()
            return True

    def decide(self, *, saw_end: bool) -> RetireCause:
        """Preserve the first recorded cause.

        See :meth:`DialEnd.decide <punt_lux.hub.dial_end.DialEnd.decide>`: the
        end of file the reader saw is the display's, else a Hub request is the Hub's,
        else the cause recorded stands.
        """
        with self._cond:
            fresh = self._end.cause is None
            cause = self._end.decide(saw_end=saw_end)
            if fresh:
                self._waiters.fail_all_locked()
            return cause

    def capture(self) -> Settlement:
        """Take the ledger: the frames still owed, in write order, once.

        Only a dial whose cause is decided is captured. A second capture returns what
        is left, which is nothing. A reply already handed over stays for its waiter to
        take: it arrived before the end.
        """
        with self._cond:
            if self._end.cause is None:
                msg = "a sink that has not ended has no ledger to capture"
                raise ValueError(msg)
            owed = self._ledger.scene_ids()
            self._ledger.clear()
            self._captured = True
            self._cond.notify_all()
            return Settlement(owed, self._accepted, self._end.cause)

    def _deliver_accept(self, accepted: AcceptedMessage) -> None:
        entry = self._ledger.accept(accepted.seq)
        # Only a scene's accept shows the display took scenes on this dial: the
        # Connect's own accept says nothing about what an earlier dial left.
        if entry.scene_id is not None:
            self._accepted = True
        if entry.kind in _CONTENT_KINDS:
            self._on_content()
        if not self._ledger:
            self._waiters.ledger_emptied_locked(accepted)

    def _deliver_rejection(self, rejected: RejectedMessage) -> None:
        entry = self._ledger.reject(rejected.seq)
        logger.error(
            "display rejected frame %d (%s%s): %s",
            rejected.seq,
            entry.kind,
            "" if entry.scene_id is None else f" {entry.scene_id}",
            rejected.reason,
        )
        if not self._ledger:
            self._waiters.ledger_emptied_locked(AcceptedMessage(seq=rejected.seq))

    def _can_write(self) -> bool:
        return self._ledger.has_room or self._captured or self._end.closing is not None
