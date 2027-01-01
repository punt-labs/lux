"""The Hub identifies the receiving Display connection for placement decisions."""

import socket

import pytest

from punt_lux.hub.dial_generation import DialEnds, DialGeneration
from punt_lux.hub.handshake_outcome import HandshakeResult
from punt_lux.hub.inbound_router import InboundRouter
from punt_lux.hub.interaction_handlers import InteractionHandlers
from punt_lux.wire.model import ReadyMessage, RemoteEventHandlerInvocation


@pytest.mark.parametrize(
    "action", ["room_placement", "button_clicked", "value_changed"]
)
def test_queued_interaction_carries_the_receiving_dial(action: str) -> None:
    ours, theirs = socket.socketpair()
    with ours, theirs:
        generation = DialGeneration(
            HandshakeResult(sock=ours, endpoint="pair", ready=ReadyMessage()),
            DialEnds(retire=lambda _g, _c: True, by_writer=lambda _g, _c: True),
        )
        handlers = InteractionHandlers()
        seen: list[str] = []
        handlers.set_fallback(lambda msg: seen.append(msg.received_on))
        router = InboundRouter(handlers)
        event = RemoteEventHandlerInvocation(element_id="b1", action=action)
        forged = event.to_dict() | {"received_on": "forged"}
        msg = RemoteEventHandlerInvocation.from_dict(forged)
        assert not msg.received_on
        router.route(generation, msg, inline=True)
        assert not seen
        router.run_held()
        assert seen == [generation.connection_id]
        generation.shut()
