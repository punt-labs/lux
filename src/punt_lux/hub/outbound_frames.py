"""Validate deferred deliveries immediately before the listener writes them."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from punt_lux.hub.inbox_notice import InboxNotice
from punt_lux.hub.inbox_registry import registry
from punt_lux.hub.room_delivery import DeferredFrame
from punt_lux.wire.model.messages.relay_frames import RequestFrame

if TYPE_CHECKING:
    from punt_lux.hub.call_entry import SessionTicket
    from punt_lux.hub.client_calls import ClientCalls
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.messages.listen import ServerFrame

__all__ = ["OutboundFrames"]


@dataclass(frozen=True, slots=True)
class OutboundFrames:
    """A socket's writer may have stalled past the lifetime of queued work."""

    connection: ConnectionId
    calls: ClientCalls
    ticket: SessionTicket

    def resolve(
        self, item: ServerFrame | InboxNotice | DeferredFrame
    ) -> ServerFrame | None:
        """Sample current readiness and discard already retired calls or watches."""
        if isinstance(item, DeferredFrame):
            return None if self.ticket.ended else item.resolve()
        if isinstance(item, InboxNotice):
            if self.ticket.ended:
                return None
            return registry.sample(self.connection, item)
        if isinstance(item, RequestFrame) and not self.calls.is_pending(
            item.request_id
        ):
            return None
        return item
