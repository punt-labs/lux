"""``ParkedWaits`` -- the FIFO of waits parked on one inbox."""

from __future__ import annotations

from collections import deque
from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.inbox_waiter import RecvWaiter

if TYPE_CHECKING:
    import asyncio
    from collections.abc import Iterator

    from punt_lux.hub.admitted_message import AdmittedMessage
    from punt_lux.kernel.connection_id import ConnectionId

__all__ = ["ParkedWaits"]


@final
class ParkedWaits:
    """The registered waits of one inbox.

    Not thread-safe by itself: the owning inbox calls every method under its lock,
    which is what makes a hand-off, a deregistration and a close atomic against one
    another (``docs/specs/topic_recv_wait.tex``).
    """

    _connection_id: ConnectionId
    _waiters: deque[RecvWaiter]
    __slots__ = ("_connection_id", "_waiters")

    def __new__(cls, connection_id: ConnectionId) -> Self:
        self = super().__new__(cls)
        self._connection_id = connection_id
        self._waiters = deque()
        return self

    def __len__(self) -> int:
        return len(self._waiters)

    def park(self, loop: asyncio.AbstractEventLoop) -> RecvWaiter:
        """Register and return a new wait that wakes on ``loop``."""
        waiter = RecvWaiter(loop, self._connection_id)
        self._waiters.append(waiter)
        return waiter

    def hand(self, admitted: AdmittedMessage) -> bool:
        """Give ``admitted`` to the first wait that can take it; ``False`` if none can.

        A wait whose loop has closed is skipped and dropped (it logs itself), so the
        message goes to the next one or stays with the caller.
        """
        return any(waiter.hand(admitted) for waiter in self._popping())

    def discard(self, waiter: RecvWaiter) -> None:
        """Deregister ``waiter``; a no-op if a producer or a close already took it."""
        if waiter in self._waiters:
            self._waiters.remove(waiter)

    def end_all(self) -> None:
        """End every parked wait: the inbox closed under them."""
        for waiter in self._popping():
            waiter.end()

    def _popping(self) -> Iterator[RecvWaiter]:
        """Yield each wait, first parked first, removing it as it is yielded."""
        while self._waiters:
            yield self._waiters.popleft()
