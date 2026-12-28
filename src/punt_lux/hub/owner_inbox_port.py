"""OwnerInbox — what a frame's owner can be told through besides a listen leg."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.messages.observer import ObserverMessage

__all__ = ["OwnerInbox", "PostToOwner"]

# Put a message on an owner's existing inbox, saying whether one took it.
type PostToOwner = Callable[[ConnectionId, ObserverMessage], bool]


class OwnerInbox(Protocol):
    """The session inboxes, as the store needs them."""

    def holds(self, key: ConnectionId) -> bool:
        """Return whether ``key`` has an inbox now."""
        ...

    def offer(self, key: ConnectionId, message: ObserverMessage) -> bool:
        """Put ``message`` on ``key``'s inbox if it has one; say whether it did."""
        ...
