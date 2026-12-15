"""``ParkedWaits`` -- the FIFO of waits parked on one inbox."""

from __future__ import annotations

from collections import deque
from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.inbox_waiter import RecvWaiter

if TYPE_CHECKING:
    import asyncio
    from collections.abc import Iterator

    from punt_lux.wire.model.messages.observer import ObserverMessage

__all__ = ["ParkedWaits"]


@final
class ParkedWaits:
    """The registered waits of one inbox.

    Not thread-safe by itself: the owning inbox calls every method under its lock,
    which is what makes a hand-off, a deregistration and a close atomic against one
    another (``docs/topic_recv_wait.tex``).
    """

    _waiters: deque[RecvWaiter]
    __slots__ = ("_waiters",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._waiters = deque()
        return self

    def __len__(self) -> int:
        return len(self._waiters)

    def park(self, loop: asyncio.AbstractEventLoop) -> RecvWaiter:
        """Register and return a new wait that wakes on ``loop``."""
        waiter = RecvWaiter(loop)
        self._waiters.append(waiter)
        return waiter

    def hand(self, message: ObserverMessage) -> bool:
        """Give ``message`` to the first wait that can take it; ``False`` if none can.

        A wait whose loop has closed is skipped and dropped, so the message goes to
        the next one or stays with the caller.
        """
        return any(waiter.hand(message) for waiter in self._popping())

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
