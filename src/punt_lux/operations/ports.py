"""Hub collaborators the operations layer is given at construction, via HubPorts."""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from punt_lux.kernel.client_host import ClientHost
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.element_factory import JsonElementFactory
from punt_lux.wire.model.messages.observer import ObserverMessage

if TYPE_CHECKING:
    from punt_lux.operations.display_port import DisplayPort
    from punt_lux.operations.hub_collaborators import InboxDepth
    from punt_lux.wire.model.ids import SceneId

__all__ = ["DirtyMarker", "ElementFactoryFor", "EnsureWriter", "HubPorts", "TakeEvent"]

# A connection-scoped element decoder — one factory per calling session.
type ElementFactoryFor = Callable[[ConnectionId], JsonElementFactory]
# Bind the session's inbox writer; idempotent.
type EnsureWriter = Callable[[ConnectionId, ClientHost], None]
# Bind the session's inbox when called and return the wait for its next business
# event (parks up to the timeout; ``None`` when none came). Awaiting something else
# before the returned wait keeps the wait on the inbox it started with.
type TakeEvent = Callable[
    [ConnectionId, float], Coroutine[object, object, ObserverMessage | None]
]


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
    take_event: TakeEvent
    inbox_depth: InboxDepth
    display_port: DisplayPort
