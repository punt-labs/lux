"""OutboxApplier: replies and interactions become sends; Stop is reported."""

from __future__ import annotations

from typing import Self

import pytest

from punt_lux.display.connection.client_generation import (
    ClientGeneration,
    GenerationMint,
)
from punt_lux.display.connection.outbound import Interaction, Reply, Stop
from punt_lux.display.connection.outbox import Outbox
from punt_lux.display.connection.outbox_applier import OutboxApplier
from punt_lux.wire.model import Message, PongMessage, RemoteEventHandlerInvocation
from tests.display.connection.connection_harness import (
    EXPLODING_HUB,
    HUB,
    RecordingHandler,
)

_Sent = list[tuple[ClientGeneration, Message, float]]


class _Setup:
    sent: _Sent
    outbox: Outbox
    handler: RecordingHandler
    applier: OutboxApplier
    __slots__ = ("applier", "handler", "outbox", "sent")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.sent = []
        self.outbox = Outbox(lambda: None)
        self.handler = RecordingHandler()
        self.applier = OutboxApplier(
            outbox=self.outbox,
            handler=self.handler,
            send=lambda g, m, n: self.sent.append((g, m, n)),
        )
        return self


@pytest.fixture
def setup() -> _Setup:
    return _Setup()


_CLICK = RemoteEventHandlerInvocation(element_id="b1", action="click")


def test_a_reply_is_sent_to_its_generation(setup: _Setup) -> None:
    gen = GenerationMint().next()
    pong = PongMessage(ts=1.0, display_ts=2.0)
    setup.outbox.post(Reply(gen, pong))
    assert (setup.applier.apply(5.0), setup.sent) == (False, [(gen, pong, 5.0)])


def test_an_interaction_is_sent_to_the_client_declaring_its_hub(
    setup: _Setup,
) -> None:
    gen = GenerationMint().next()
    setup.handler.declare_hub(HUB.wire_token, gen)
    setup.outbox.post(Interaction(1, HUB.wire_token, _CLICK))
    setup.applier.apply(0.0)
    assert setup.sent == [(gen, _CLICK, 0.0)]


@pytest.mark.parametrize("token", ["elsewhere:1", None])
def test_an_interaction_for_no_live_hub_is_dropped(
    setup: _Setup, token: str | None
) -> None:
    setup.outbox.post(Interaction(1, token, _CLICK))
    setup.applier.apply(0.0)
    assert setup.sent == []


def test_stop_is_reported_and_the_items_around_it_are_still_applied(
    setup: _Setup,
) -> None:
    gen = GenerationMint().next()
    pong = PongMessage(ts=1.0, display_ts=2.0)
    setup.outbox.post(Reply(gen, pong))
    setup.outbox.post(Stop())
    setup.outbox.post(Reply(gen, pong))
    assert (setup.applier.apply(0.0), len(setup.sent)) == (True, 2)


def test_an_empty_outbox_applies_nothing(setup: _Setup) -> None:
    assert (setup.applier.apply(0.0), setup.sent) == (False, [])


def test_a_failing_lookup_propagates(setup: _Setup) -> None:
    setup.outbox.post(Interaction(1, EXPLODING_HUB, _CLICK))
    with pytest.raises(RuntimeError, match="hub lookup failure"):
        setup.applier.apply(0.0)
