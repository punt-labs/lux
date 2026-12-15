"""``BoundedQueue`` -- a bounded FIFO of undelivered messages that drops the oldest."""

from __future__ import annotations

import logging
from collections import deque
from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from punt_lux.hub.admitted_message import AdmittedMessage
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.messages.observer import ObserverMessage

logger = logging.getLogger(__name__)

__all__ = ["BoundedQueue"]


@final
class BoundedQueue:
    """The messages one session has been sent and not yet taken.

    Not thread-safe by itself: the owning inbox calls every method under its lock,
    which is what keeps the bound exact. When full, a new message drops and logs the
    oldest undelivered one, so the newest is always admitted and an undrained inbox
    never grows without end. It is a backstop, not a delivery quota.

    A message taken and then given back keeps its place: the queue is ordered by
    admission sequence. When the returned messages do not fit, the newest queued
    ones are evicted and logged, so a returned message is lost only when more were
    returned than the queue holds.
    """

    _connection_id: ConnectionId
    _capacity: int
    _items: deque[AdmittedMessage]
    __slots__ = ("_capacity", "_connection_id", "_items")

    def __new__(cls, connection_id: ConnectionId, capacity: int) -> Self:
        if capacity < 1:
            msg = f"BoundedInbox capacity must be positive, got {capacity!r}"
            raise ValueError(msg)
        self = super().__new__(cls)
        self._connection_id = connection_id
        self._capacity = capacity
        self._items = deque()
        return self

    def __len__(self) -> int:
        return len(self._items)

    def append(self, admitted: AdmittedMessage) -> None:
        """Add ``admitted`` at the back; when full, drop and log the oldest first."""
        if len(self._items) >= self._capacity:
            self._drop_oldest()
        self._items.append(admitted)

    def restore(self, admitted: AdmittedMessage) -> None:
        """Put back a message that was taken but not delivered, in admission order.

        When that leaves the queue over capacity the newest queued messages are
        evicted and logged, so the returned message, one of the oldest, stays.
        """
        ordered = sorted((*self._items, admitted), key=lambda item: item.sequence)
        self._items = deque(ordered)
        while len(self._items) > self._capacity:
            self._log_drop(self._items.pop())

    def popleft(self) -> AdmittedMessage:
        """Remove and return the oldest message."""
        return self._items.popleft()

    def drain(self) -> tuple[ObserverMessage, ...]:
        """Return every message in arrival order and empty the queue."""
        drained = tuple(item.message for item in self._items)
        self._items.clear()
        return drained

    def _drop_oldest(self) -> None:
        """Discard the front message so a full queue admits the newest; log the loss."""
        if not self._items:
            return
        self._log_drop(self._items.popleft())

    def _log_drop(self, dropped: AdmittedMessage) -> None:
        logger.warning(
            "%s inbox full at %d; dropping undelivered observer message on %r",
            self._connection_id,
            self._capacity,
            dropped.message.topic,
        )
