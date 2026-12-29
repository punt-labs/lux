"""OwnerPresencePort — what an owner's comings, goings and acks mean to its frames.

``ClientLifecycle`` knows when a connection's owner goes or returns; the frame
store knows which frames that connection owns. This port is the one thing the
lifecycle needs from the frames, so it depends on that and not on the store.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, Self, final, runtime_checkable

if TYPE_CHECKING:
    from punt_lux.hub.owner import Owner
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.messages.end_notices import OwedEnd
    from punt_lux.wire.model.messages.kept_frame import KeptFrame

__all__ = ["NoOwnedFrames", "OwnerPresencePort"]


@runtime_checkable
class OwnerPresencePort(Protocol):
    """Told, under the store lock, when an owner goes or returns."""

    def owner_left(self, connection_id: ConnectionId) -> None:
        """Schedule removal of the frames ``connection_id`` owns."""
        ...

    def owner_returned(self, owner: Owner) -> None:
        """Cancel the scheduled removal of ``owner``'s frames and re-own them.

        The unowned elements of the scenes in those frames become ``owner``'s.
        """
        ...

    def post_owed_ends(self, connection_id: ConnectionId) -> None:
        """Put every end still owed to ``connection_id`` in its inbox."""
        ...

    def owed_ends(self, connection_id: ConnectionId) -> tuple[OwedEnd, ...]:
        """Return every end ``connection_id`` has not acknowledged."""
        ...

    def kept_frames(self, connection_id: ConnectionId) -> tuple[KeptFrame, ...]:
        """Return the frames the Hub still holds for ``connection_id``."""
        ...

    def acknowledge_end(self, connection_id: ConnectionId, end: OwedEnd) -> bool:
        """Forget ``end`` for ``connection_id``, which has heard it.

        Returns whether it was still owed.
        """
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

    def owner_returned(self, owner: Owner) -> None:
        """Own nothing, so cancel and re-own nothing."""
        _ = owner

    def post_owed_ends(self, connection_id: ConnectionId) -> None:
        """Owe nothing, so post nothing."""
        _ = connection_id

    def owed_ends(self, connection_id: ConnectionId) -> tuple[OwedEnd, ...]:
        """Owe nothing."""
        _ = connection_id
        return ()

    def kept_frames(self, connection_id: ConnectionId) -> tuple[KeptFrame, ...]:
        """Keep nothing."""
        _ = connection_id
        return ()

    def acknowledge_end(self, connection_id: ConnectionId, end: OwedEnd) -> bool:
        """Owe nothing, so there is nothing to forget."""
        _ = (connection_id, end)
        return False
