"""OwnerPresencePort — what a connection's coming and going means to its frames.

``ClientLifecycle`` knows when a connection's listen leg attaches or goes; the frame
store knows which frames that connection owns. This port is the one thing the
lifecycle needs from the frames, so it depends on that and not on the store.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, Self, final, runtime_checkable

if TYPE_CHECKING:
    from punt_lux.kernel.connection_id import ConnectionId

__all__ = ["NoOwnedFrames", "OwnerPresencePort"]


@runtime_checkable
class OwnerPresencePort(Protocol):
    """Told, under the store lock, when an owner's leg goes or returns."""

    def owner_left(self, connection_id: ConnectionId) -> None:
        """Schedule removal of the frames ``connection_id`` owns."""
        ...

    def owner_returned(self, connection_id: ConnectionId) -> None:
        """Cancel the scheduled removal of the frames ``connection_id`` owns."""
        ...


@final
class NoOwnedFrames:
    """The Null Object: a lifecycle used before any frame store is bound."""

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    def owner_left(self, connection_id: ConnectionId) -> None:
        """Own nothing, so schedule nothing."""
        _ = connection_id

    def owner_returned(self, connection_id: ConnectionId) -> None:
        """Own nothing, so cancel nothing."""
        _ = connection_id
