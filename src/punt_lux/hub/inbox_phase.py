"""The two phases of an inbox: open, which holds messages and waits, and closed.

An inbox is open until its session ends. The open phase owns the queue and the
parked waits and decides what a put, a take, a settled wait and a cancelled wait
do; closing it discards the queue, ends every parked wait and yields the closed
phase, which admits nothing and answers every wait with an error. Neither phase
locks: the owning :class:`~punt_lux.hub.inbox_queue.BoundedInbox` calls them under
its lock. The protocol is specified in ``docs/topic_recv_wait.tex``.
"""

from __future__ import annotations

import asyncio
import itertools
import logging
from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.admitted_message import AdmittedMessage
from punt_lux.hub.bounded_queue import BoundedQueue
from punt_lux.hub.inbox_closed_error import InboxClosedError
from punt_lux.hub.inbox_waiter import RecvWaiter
from punt_lux.hub.parked_waits import ParkedWaits

if TYPE_CHECKING:
    from collections.abc import Iterator

    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.messages.observer import ObserverMessage

logger = logging.getLogger(__name__)

__all__ = ["ClosedInbox", "OpenInbox"]


@final
class ClosedInbox:
    """An inbox whose session ended: it holds nothing and refuses every wait."""

    _connection_id: ConnectionId
    __slots__ = ("_connection_id",)

    def __new__(cls, connection_id: ConnectionId) -> Self:
        self = super().__new__(cls)
        self._connection_id = connection_id
        return self

    def admit(self, message: ObserverMessage) -> None:
        """Drop ``message``, logging the loss: the session it was for is gone."""
        self._log_drop(message)

    def poll_or_park(self, timeout: float) -> ObserverMessage | RecvWaiter | None:
        """Refuse a new wait.

        Raises:
            InboxClosedError: always.
        """
        del timeout
        raise InboxClosedError(f"inbox of {self._connection_id} is closed")

    def conclude(self, waiter: RecvWaiter) -> ObserverMessage | None:
        """Finish a wait woken by the close: its handed message, else closed.

        Raises:
            InboxClosedError: the close ended the wait before it was handed one.
        """
        if waiter.is_ended_empty():
            raise InboxClosedError(f"inbox of {self._connection_id} is closed")
        return waiter.take_delivery()

    def abandon(self, waiter: RecvWaiter) -> None:
        """Drop the message a cancelled wait was handed; no queue remains for it."""
        dropped = waiter.take_message()
        if dropped is not None:
            self._log_drop(dropped.message)

    def closed(self) -> Self:
        """Return itself: closing is idempotent."""
        return self

    def drain(self) -> tuple[ObserverMessage, ...]:
        """Return nothing: a closed inbox holds no messages."""
        return ()

    def depth(self) -> int:
        """Return zero: a closed inbox holds no messages."""
        return 0

    def waiting(self) -> int:
        """Return zero: a closed inbox has no parked waits."""
        return 0

    def _log_drop(self, dropped: ObserverMessage) -> None:
        logger.warning(
            "%s inbox is closed; dropping undelivered observer message on %r",
            self._connection_id,
            dropped.topic,
        )


@final
class OpenInbox:
    """An inbox that is taking messages: the queue and the parked waits."""

    _connection_id: ConnectionId
    _queue: BoundedQueue
    _waits: ParkedWaits
    _sequence: Iterator[int]
    __slots__ = ("_connection_id", "_queue", "_sequence", "_waits")

    def __new__(cls, connection_id: ConnectionId, capacity: int) -> Self:
        self = super().__new__(cls)
        self._connection_id = connection_id
        self._queue = BoundedQueue(connection_id, capacity)
        self._waits = ParkedWaits()
        self._sequence = itertools.count()
        return self

    def admit(self, message: ObserverMessage) -> None:
        """Stamp ``message`` with its publication number, then hand off or queue it."""
        admitted = AdmittedMessage(next(self._sequence), message)
        if self._waits.hand(admitted):
            return
        self._queue.append(admitted)

    def poll_or_park(self, timeout: float) -> ObserverMessage | RecvWaiter | None:
        """Take a queued message now, else park a new wait, else report none.

        A ``timeout`` of zero or less never parks. Called inside a coroutine, so the
        new wait wakes on the caller's event loop.
        """
        if len(self._queue):
            return self._queue.popleft().message
        return self._park(timeout)

    def conclude(self, waiter: RecvWaiter) -> ObserverMessage | None:
        """Finish a wait that was woken or ran out: its message, ``None``, or closed.

        A message handed to the waiter wins even when the bound passed at the same
        instant, so a hand-off is never dropped at the timeout edge.
        """
        if waiter.is_ended_empty():
            raise InboxClosedError(f"inbox of {self._connection_id} is closed")
        self._waits.discard(waiter)
        return waiter.take_delivery()

    def abandon(self, waiter: RecvWaiter) -> None:
        """Deregister a cancelled wait and give back any message handed to it.

        The message goes to the next parked wait, else back into the queue at its
        place in publication order; if that overfills the queue the newest queued
        messages are evicted.
        """
        self._waits.discard(waiter)
        admitted = waiter.take_message()
        if admitted is not None:
            self._readmit(admitted)

    def closed(self) -> ClosedInbox:
        """Discard the queue, end every parked wait and return the closed phase."""
        self._discard_queue()
        self._waits.end_all()
        return ClosedInbox(self._connection_id)

    def drain(self) -> tuple[ObserverMessage, ...]:
        """Return every queued message in arrival order and empty the queue."""
        return self._queue.drain()

    def depth(self) -> int:
        """Return the queued-but-undelivered count."""
        return len(self._queue)

    def waiting(self) -> int:
        """Return the number of parked waits."""
        return len(self._waits)

    def _park(self, timeout: float) -> RecvWaiter | None:
        if timeout <= 0:
            return None
        return self._waits.park(asyncio.get_running_loop())

    def _readmit(self, admitted: AdmittedMessage) -> None:
        if self._waits.hand(admitted):
            return
        self._queue.restore(admitted)

    def _discard_queue(self) -> None:
        dropped = self._queue.drain()
        if dropped:
            logger.info(
                "%s inbox closed with %d undelivered message(s); discarding",
                self._connection_id,
                len(dropped),
            )
