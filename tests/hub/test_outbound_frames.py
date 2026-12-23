"""A stalled writer cannot signal readiness after the session ends."""

import asyncio

from punt_lux.hub.call_entry import SessionTicket
from punt_lux.hub.client_calls import ClientCalls
from punt_lux.hub.inbox_notice import InboxNotice
from punt_lux.hub.inbox_registry import registry
from punt_lux.hub.outbound_frames import OutboundFrames
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.messages.inbox_frame import InboxFrame
from punt_lux.wire.model.messages.observer import ObserverMessage


def test_ended_ticket_discards_unsent_notice() -> None:
    async def exercise() -> None:
        owner = ConnectionId("stalled-writer")
        ticket = SessionTicket(1)
        writer = OutboundFrames(owner, ClientCalls(), ticket)
        watch = InboxNotice(asyncio.Queue())
        registry.watch(owner, watch)
        try:
            with registry.lock:
                inbox = registry.ensure(owner)
            inbox.put(ObserverMessage(topic="form.submit", payload={}))
            await asyncio.sleep(0)
            ticket.end()
            assert writer.resolve(watch) is None
            assert registry.sample(owner, watch) == InboxFrame(revision=1, pending=True)
        finally:
            registry.drop(owner)

    asyncio.run(exercise())
