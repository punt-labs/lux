"""RequestExchange -- how one request of a kind holds the dial and waits for its reply.

A request locks its kind, writes on the dial it was made for, and waits for the one
reply that write elicits, from the dial's sink when a listener reads it and from the
dial's socket when none does. One lock per reply kind, held across the write and the
wait, keeps at most one request of a kind in flight on a dial; a reply that outlived
its wait is told apart by the stamp or number it echoes. The wait for
the acks of what was written (``ack``) is a request of its own: it writes nothing,
and its stamp goes unused. The locks
belong to the link, not to any one dial or request port, so every port made for a
dial, however many and however often, queues behind the same three.

Each request has two budgets, spent one after the other: the wait for its request
lock, and, once the lock is held, the wait for the reply, which gets its full
timeout from the send. A lock wait that spends its budget raises
:class:`DisplayBusyError`, sends nothing and retires nothing: another request of
the kind holds the dial, which says nothing of the display.

Lock order: a request lock, then the connection's state lock, then the dial's
socket lock, then the sink's lock; a caller holds at most one request lock.
"""

from __future__ import annotations

import contextlib
import itertools
import threading
import time
from typing import TYPE_CHECKING, Literal, Self, final

from punt_lux.hub.display_busy import DisplayBusyError

if TYPE_CHECKING:
    from collections.abc import Generator

    from punt_lux.hub.dial_generation import DialGeneration
    from punt_lux.hub.display_connection import DisplayConnection
    from punt_lux.hub.display_replies import DisplayReplies
    from punt_lux.hub.pending import Pending
    from punt_lux.wire.model import Message

__all__ = ["RequestExchange", "RequestKind"]

type RequestKind = Literal["ping", "query", "ack"]

# A ping's timestamp must exceed the last one's by at least this: the wall clock
# alone can repeat within a tick, and a pong is matched by the ts it echoes.
_TS_STEP = 1e-6


@final
class RequestExchange:
    """The locking and the waiting every request port shares."""

    _connection: DisplayConnection
    _replies: DisplayReplies
    _budget: float
    _locks: dict[RequestKind, threading.Lock]
    _last_ts: dict[RequestKind, float]  # per kind: each rises under its own lock
    _query_numbers: itertools.count[int]  # drawn only under the query lock
    __slots__ = (
        "_budget",
        "_connection",
        "_last_ts",
        "_locks",
        "_query_numbers",
        "_replies",
    )

    def __new__(
        cls, connection: DisplayConnection, replies: DisplayReplies, budget: float
    ) -> Self:
        self = super().__new__(cls)
        self._connection = connection
        self._replies = replies
        self._budget = budget
        self._locks = {
            "ping": threading.Lock(),
            "query": threading.Lock(),
            "ack": threading.Lock(),
        }
        self._last_ts = {"ping": 0.0, "query": 0.0, "ack": 0.0}
        self._query_numbers = itertools.count(1)
        return self

    def current(self) -> DialGeneration:
        """Get the active dial for a request port, raising if absent."""
        return self._connection.require()

    @contextlib.contextmanager
    def exclusive(
        self, kind: RequestKind, budget: float | None = None
    ) -> Generator[float]:
        """Hold the ``kind`` lock and yield the stamp its request carries.

        Busy if the wait for the lock spends ``budget``. A pong is matched by the
        ``ts`` it echoes, so two requests of a kind must never share a stamp: it is
        made only here, inside the hold, and rises on every request of the kind.

        Any interaction an inline wait decoded runs on this thread when the block
        ends, after the request lock and the reader slot are released.
        """
        lock = self._locks[kind]
        wait = self._budget if budget is None else budget
        if not lock.acquire(timeout=max(wait, 0.0)):
            msg = f"a {kind} request is already in flight"
            raise DisplayBusyError(msg)
        try:
            stamp = max(time.time(), self._last_ts[kind] + _TS_STEP)
            self._last_ts[kind] = stamp
            yield stamp
        finally:
            lock.release()
            # Interactions an inline read held run here: no request lock, no slot.
            self._replies.run_held()

    @contextlib.contextmanager
    def numbered_query(self, budget: float | None = None) -> Generator[int]:
        """Hold the query lock and yield the number this query carries.

        Raises :class:`DisplayBusyError` as :meth:`exclusive` does.
        """
        with self.exclusive("query", budget):
            yield next(self._query_numbers)

    def answer[R: Message](
        self,
        generation: DialGeneration,
        pending: Pending[object, R],
        budget: float | None = None,  # None: the standing budget
    ) -> R | None:
        """Wait ``budget`` for ``pending``'s reply on the dial the request went out on.

        The wait starts now, from the send: the time spent queued for the request
        lock was a separate budget.
        """
        wait = self._budget if budget is None else budget
        try:
            return self._replies.await_reply(
                generation, pending, time.monotonic() + wait
            )
        finally:
            generation.abandon(pending)
