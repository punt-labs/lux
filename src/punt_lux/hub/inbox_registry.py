"""Pair a socket and its inbox regardless of which one arrives first."""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.inbox_queue import BoundedInbox

if TYPE_CHECKING:
    from punt_lux.hub.inbox_notice import InboxNotice
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.messages.inbox_frame import InboxFrame
    from punt_lux.wire.model.messages.observer import ObserverMessage

__all__ = ["InboxRegistry", "registry"]


@final
class InboxRegistry:
    """Guard queue allocation, delivery and listener replacement with one lock."""

    __slots__ = ("_boxes", "_lock", "_watches")
    _boxes: dict[ConnectionId, BoundedInbox]
    _watches: dict[ConnectionId, InboxNotice]
    _lock: threading.Lock

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._boxes = {}
        self._watches = {}
        self._lock = threading.Lock()
        return self

    @property
    def lock(self) -> threading.Lock:
        """Hold across a writer-generation check and its enqueue."""
        return self._lock

    def lookup(self, key: ConnectionId) -> BoundedInbox | None:
        """Look up an inbox without creating one. Caller holds the registry lock."""
        return self._boxes.get(key)

    def ensure(self, key: ConnectionId) -> BoundedInbox:
        """Allocate once, attaching any waiting socket. Caller holds the lock."""
        if key not in self._boxes:
            self._boxes[key] = BoundedInbox(key)
            self._boxes[key].watch(self._watches.get(key))
        return self._boxes[key]

    def holds(self, key: ConnectionId) -> bool:
        """Return whether ``key`` has an inbox now."""
        with self._lock:
            return self.lookup(key) is not None

    def open(self, key: ConnectionId) -> bool:
        """Give ``key`` an inbox; say whether it had none until now."""
        with self._lock:
            if key in self._boxes:
                return False
            self.ensure(key)
            return True

    def offer(self, key: ConnectionId, message: ObserverMessage) -> bool:
        """Put ``message`` on ``key``'s inbox, never resurrecting a dropped one.

        The lookup and the put share one hold, so a concurrent :meth:`drop`
        leaves the message either delivered or refused, never in an orphan.
        """
        with self._lock:
            if (inbox := self.lookup(key)) is None:
                return False
            inbox.put(message)
            return True

    def watch(self, key: ConnectionId, notice: InboxNotice) -> None:
        """Observe this owner without giving an unsubscribed owner a new inbox."""
        with self._lock:
            self._watches[key] = notice
            if inbox := self.lookup(key):
                inbox.watch(notice)

    def unwatch(self, key: ConnectionId, notice: InboxNotice) -> None:
        """Only the socket that installed the watch can remove it."""
        with self._lock:
            if self._watches.get(key) is notice:
                del self._watches[key]
                if inbox := self.lookup(key):
                    inbox.watch(None)

    def checkpoint(self, key: ConnectionId, notice: InboxNotice, request: int) -> None:
        """Acknowledge only the current socket, without allocating an inbox."""
        with self._lock:
            if self._watches.get(key) is not notice:
                return
            inbox = self.lookup(key)
            if inbox is None:
                notice.checkpoint(request)
            else:
                inbox.checkpoint(notice, request)

    def sample(self, key: ConnectionId, notice: InboxNotice) -> InboxFrame | None:
        """Check currency again at send time, including after a takeover."""
        with self._lock:
            if inbox := self.lookup(key):
                return inbox.sample(notice)
            # Take the token anyway, or the next inbox could never queue one.
            notice.sample()
            return None

    def has_unread(self, key: ConnectionId, notice: InboxNotice) -> bool:
        """Return whether ``notice`` still watches an owner with unread input."""
        with self._lock:
            if self._watches.get(key) is not notice:
                return False
            inbox = self.lookup(key)
            return inbox is not None and inbox.depth() > 0

    def replace(self, key: ConnectionId) -> BoundedInbox | None:
        """Swap queues for a test drain, keeping the listener on the new queue."""
        with self._lock:
            old = self._boxes.pop(key, None)
            if old is not None:
                old.watch(None)
                self.ensure(key)
            return old

    def drop(self, key: ConnectionId) -> None:
        """Close the inbox on departure; the watch waits for the next one.

        A socket can outlive the session it watches, so only its own
        :meth:`unwatch` removes it.
        """
        with self._lock:
            inbox = self._boxes.pop(key, None)
        if inbox is not None:
            inbox.close()


registry = InboxRegistry()
