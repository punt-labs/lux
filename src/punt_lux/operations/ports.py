"""Hub collaborators the operations layer is given at construction, via HubPorts."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from punt_lux.kernel.client_host import ClientHost
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations.board import BoardAccess, BoardOperations, Unplaced
from punt_lux.operations.session_inbox import SessionInbox
from punt_lux.wire.model.element_factory import JsonElementFactory

if TYPE_CHECKING:
    from punt_lux.operations.display_port import DisplayPort
    from punt_lux.operations.hub_collaborators import InboxDepth
    from punt_lux.wire.model.ids import SceneId

__all__ = ["BindInbox", "DirtyMarker", "ElementFactoryFor", "EnsureWriter", "HubPorts"]

# A connection-scoped element decoder — one factory per calling session.
type ElementFactoryFor = Callable[[ConnectionId], JsonElementFactory]
# Bind the session's inbox writer; idempotent.
type EnsureWriter = Callable[[ConnectionId, ClientHost], None]
# Bind the session's inbox now, synchronously; raises ``InboxClosedError`` when the
# session has none. The caller waits on the returned inbox, so no await between
# binding and waiting can move the wait onto another session's inbox.
type BindInbox = Callable[[ConnectionId], SessionInbox]


@runtime_checkable
class DirtyMarker(Protocol):
    """The signals a Hub write sends the background replicator."""

    def mark_dirty(self, scene_id: SceneId) -> None:
        """Record a changed scene so the replicator resends it."""

    def mark_menus(self) -> None:
        """Flag that the menu registry changed so the replicator re-reads and pushes."""


@dataclass(frozen=True, slots=True)
class HubPorts:
    """The presentation-provided Hub collaborators the concern classes compose."""

    element_factory: ElementFactoryFor
    ensure_writer: EnsureWriter
    bind_inbox: BindInbox
    inbox_depth: InboxDepth
    display_port: DisplayPort
    board_access: BoardAccess = field(default_factory=Unplaced)

    def board(self) -> BoardOperations:
        """Bind this Hub's trusted access provider to its durable Room store."""
        return BoardOperations.local(self.board_access)
