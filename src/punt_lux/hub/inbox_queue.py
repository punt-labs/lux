"""The per-connection inbox a subscriber's ``recv`` leg drains.

A :class:`BoundedInbox` is one MCP session's FIFO of undelivered
``ObserverMessage`` fan-outs, and the registry of the waits parked on it. It is a
lock around a phase object -- open, then closed -- that owns the queue and the
parked waits (:mod:`punt_lux.hub.inbox_phase`). When a full queue admits a new
message the oldest undelivered one is dropped and the loss is logged, a backstop
for an inbox whose ``recv`` leg has stopped draining, not a delivery quota.

The primitive is deliberately its own module, separate from the connection
registry and Hub-writer wiring in :mod:`punt_lux.hub.inbox`: the registry
owns *which* connection has an inbox, the inbox owns *what* a single connection's
queue and parked waits do. The wait protocol is specified and model-checked in
``docs/specs/topic_recv_wait.tex``.
"""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.inbox_phase import ClosedInbox, OpenInbox
from punt_lux.hub.inbox_waiter import RecvWaiter
from punt_lux.hub.wait_call import WaitCall

if TYPE_CHECKING:
    from punt_lux.hub.inbox_notice import InboxNotice
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.messages.inbox_frame import InboxFrame
    from punt_lux.wire.model.messages.observer import ObserverMessage

__all__ = ["INBOX_CAPACITY", "BoundedInbox"]

# The most messages one inbox keeps before the oldest undelivered one is
# dropped. Mirrors the callback hold's ``_HOLD_CAPACITY``.
INBOX_CAPACITY = 32


@final
class BoundedInbox:
    """One connection's inbox: a message queue and the waits parked on it.

    Every message is in exactly one place: the queue, the hand of the wait it was
    given to, or gone (returned to a wait, or discarded at close). A producer hands
    a message to the first parked wait, else queues it; a wait cancelled after being
    handed a message gives it back, to the next parked wait or its place in the
    queue by publication order; ``close`` discards the queue and ends every parked
    wait. All of it runs under one lock, so each is atomic against every other
    (``docs/specs/topic_recv_wait.tex``, invariants I1 to I7).

    Lock discipline. The lock is a strict LEAF: every holder touches only the phase
    object's queue, waiters and logger, and acquires no other lock. Waking a waiter
    (``loop.call_soon_threadsafe``) schedules a callback and runs none. A wait parks
    on its own future, holding no lock, so a producer is never stalled behind a
    waiting consumer and a parked wait holds no thread. The one place the lock nests
    under another is ``inbox.offer``: ``_inboxes_lock`` -> this lock, one-way and
    never reversed.
    """

    _lock: threading.Lock
    _phase: OpenInbox | ClosedInbox
    _notice: InboxNotice | None
    __slots__ = ("_lock", "_notice", "_phase")

    def __new__(
        cls, connection_id: ConnectionId, capacity: int = INBOX_CAPACITY
    ) -> Self:
        self = super().__new__(cls)
        self._lock = threading.Lock()
        self._notice = None
        self._phase = OpenInbox(connection_id, capacity)
        return self

    def watch(self, notice: InboxNotice | None) -> None:
        """Replace the socket subscription and sample the backlog atomically."""
        with self._lock:
            self._notice = notice
            self._changed()

    def checkpoint(self, notice: InboxNotice, request: int) -> None:
        """Serialize a consent boundary against puts, drains and replacement."""
        with self._lock:
            if self._notice is notice:
                notice.checkpoint(request)

    def sample(self, notice: InboxNotice) -> InboxFrame | None:
        """Only the current socket can read the latest pending flag."""
        with self._lock:
            return notice.sample() if self._notice is notice else None

    def _changed(self, *, published: bool = False) -> None:
        if self._notice is not None:
            self._notice.observe(self._phase.depth(), published=published)

    def _read(self) -> None:
        if self._notice is not None:
            self._notice.read()

    def put(self, message: ObserverMessage) -> None:
        """Hand ``message`` to the first parked wait, else enqueue it.

        When the queue is full the oldest undelivered message is dropped and logged.
        A closed inbox admits nothing: its session is gone.
        """
        with self._lock:
            self._phase.admit(message)
            self._changed(published=True)

    async def take(self, timeout: float) -> ObserverMessage | None:
        """Return the next message, parking up to ``timeout`` seconds for one.

        ``None`` means nothing arrived: the queue was empty at a zero ``timeout``,
        or the wait ran out. The wait registers a waiter and parks on its future,
        holding no lock and no thread. Cancelling the wait deregisters its waiter,
        and a message already handed to it goes back into the queue at its place in
        publication order (or to the next waiter), so a cancelled wait never takes an
        event it cannot return. If the queue is full, the newest queued message is
        evicted and logged, even one an earlier cancelled wait handed back; the
        message being returned is never the one evicted.

        Raises:
            InboxClosedError: the inbox was closed before or while waiting.
        """
        with self._lock:
            entry = self._phase.poll_or_park(timeout)
            self._changed()
            if entry is not None and not isinstance(entry, RecvWaiter):
                self._read()
        if not isinstance(entry, RecvWaiter):
            return entry
        return await WaitCall(entry, self._abandon, self._conclude).run(timeout)

    def close(self) -> None:
        """Close the inbox: discard the queue and end every parked wait. Idempotent."""
        with self._lock:
            self._phase = self._phase.closed()
            self._notice = None

    def drain(self) -> tuple[ObserverMessage, ...]:
        """Return every queued message in arrival order and clear the inbox."""
        with self._lock:
            messages = self._phase.drain()
            self._changed()
            return messages

    def depth(self) -> int:
        """Return the queued-but-undelivered count -- observational, per ``len()``."""
        with self._lock:
            return self._phase.depth()

    def waiting(self) -> int:
        """Return the number of parked waits -- observational."""
        with self._lock:
            return self._phase.waiting()

    def _conclude(self, waiter: RecvWaiter) -> ObserverMessage | None:
        with self._lock:
            return self._phase.conclude(waiter)

    def _abandon(self, waiter: RecvWaiter) -> None:
        with self._lock:
            self._phase.abandon(waiter)
            self._changed()
