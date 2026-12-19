"""FrameHandler decisions: what the loop does with a handler's answer."""

from __future__ import annotations

from punt_lux.display.connection import ClientGeneration
from punt_lux.display.connection.arrivals import Arrival
from punt_lux.display.connection.frame_handler import FrameDecision
from punt_lux.wire.model import ConnectMessage, Message, PongMessage
from tests.display.connection.connection_harness import (
    RecordingHandler,
    ServedDisplay,
    wait_for,
)


class _Refusing(RecordingHandler):
    """Answers every Connect with a reply and an order to close."""

    __slots__ = ()

    def handle(self, generation: ClientGeneration, message: Message) -> FrameDecision:
        del generation, message
        return FrameDecision(replies=(PongMessage(ts=8.0),), keep_open=False)


class TestFrameDecision:
    def test_the_default_decision_is_silent_and_keeps_the_peer(self) -> None:
        decision = FrameDecision()
        assert (decision.replies, decision.arrivals, decision.keep_open) == (
            (),
            (),
            True,
        )


class TestLoopFollowsTheDecision:
    def test_replies_go_out_and_a_refusal_closes_the_connection(self) -> None:
        with ServedDisplay(_Refusing()) as server:
            peer = server.dial()
            peer.receive()
            peer.send(ConnectMessage(name="n", kind="hub", hub_id="x:1"))
            reply = peer.receive(1.0)
            assert isinstance(reply, PongMessage)
            assert peer.is_closed_by_display()

    def test_a_refused_peer_is_reported_departed(self) -> None:
        with ServedDisplay(_Refusing()) as server:
            peer = server.dial()
            peer.receive()
            peer.send(ConnectMessage(name="n", kind="hub", hub_id="x:1"))
            got: list[Arrival] = wait_for(server, 1)
        assert len(got) == 1
