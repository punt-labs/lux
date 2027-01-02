"""OutboxApplier: replies sent, interactions offered and reported, Stop noted."""

from __future__ import annotations

from typing import Self
from unittest.mock import MagicMock

import pytest

from punt_lux.display.connection.client_generation import (
    ClientGeneration,
    GenerationMint,
)
from punt_lux.display.connection.delivery_report import (
    Delivery,
    DeliveryReport,
    InteractionOutcome,
)
from punt_lux.display.connection.inbox import Inbox
from punt_lux.display.connection.link_requests import (
    HubTerminalRequest,
    TerminalWanted,
)
from punt_lux.display.connection.outbound import Interaction, Reply, Stop
from punt_lux.display.connection.outbox import Outbox
from punt_lux.display.connection.outbox_applier import OutboxApplier
from punt_lux.display.connection.raw_frame import RawFrame
from punt_lux.display.connection.screenshot_captured import ScreenshotCaptured
from punt_lux.display.connection.wake_gate import WakeGate
from punt_lux.wire.model import (
    Message,
    PongMessage,
    QueryRequest,
    RemoteEventHandlerInvocation,
)
from tests.display.connection.connection_harness import (
    HUB,
)

_Sent = list[tuple[ClientGeneration, Message, float]]
_Offered = list[tuple[Interaction, float]]


class _Setup:
    sent: _Sent
    offered: _Offered
    answer: Delivery | None
    outbox: Outbox
    inbox: Inbox
    applier: OutboxApplier
    terminal: MagicMock
    screenshots: MagicMock
    __slots__ = (
        "answer",
        "applier",
        "inbox",
        "offered",
        "outbox",
        "screenshots",
        "sent",
        "terminal",
    )

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.sent = []
        self.offered = []
        self.answer = None
        self.terminal = MagicMock()
        self.screenshots = MagicMock()
        self.outbox = Outbox(lambda: None)
        self.inbox = Inbox(WakeGate())
        self.applier = OutboxApplier(
            outbox=self.outbox,
            inbox=self.inbox,
            send=lambda g, m, n: self.sent.append((g, m, n)),
            offer=self._offer,
            terminal=self.terminal,
            screenshots=self.screenshots,
        )
        return self

    def _offer(self, item: Interaction, now: float) -> tuple[InteractionOutcome, ...]:
        self.offered.append((item, now))
        if self.answer is None:
            return ()
        return (InteractionOutcome(item.key, self.answer),)


@pytest.fixture
def setup() -> _Setup:
    return _Setup()


_CLICK = RemoteEventHandlerInvocation(element_id="b1", action="click")


def test_a_reply_is_sent_to_its_generation(setup: _Setup) -> None:
    gen = GenerationMint().next()
    pong = PongMessage(ts=1.0, display_ts=2.0)
    setup.outbox.post(Reply(gen, pong))
    assert (setup.applier.apply(5.0), setup.sent) == (False, [(gen, pong, 5.0)])


def test_an_interaction_is_offered_to_the_client_declaring_its_hub(
    setup: _Setup,
) -> None:
    item = Interaction(1, HUB.wire_token, _CLICK)
    setup.outbox.post(item)
    setup.applier.apply(0.0)
    assert (setup.offered, setup.sent, setup.inbox.drain()) == (
        [(item, 0.0)],
        [],
        (),
    )


def test_an_offer_answered_deferred_is_reported_deferred(setup: _Setup) -> None:
    setup.answer = "deferred"
    setup.outbox.post(Interaction(1, "elsewhere:1", _CLICK))
    setup.applier.apply(0.0)
    assert setup.inbox.drain() == (
        DeliveryReport((InteractionOutcome(1, "deferred"),)),
    )


def test_a_refused_offer_is_reported_refused(setup: _Setup) -> None:
    setup.answer = "refused"
    setup.outbox.post(Interaction(4, HUB.wire_token, _CLICK))
    setup.applier.apply(0.0)
    assert setup.inbox.drain() == (DeliveryReport((InteractionOutcome(4, "refused"),)),)


def test_one_report_carries_every_outcome_of_one_apply(setup: _Setup) -> None:
    setup.answer = "deferred"
    setup.outbox.post(Interaction(1, HUB.wire_token, _CLICK))
    setup.outbox.post(Interaction(2, HUB.wire_token, _CLICK))
    setup.applier.apply(0.0)
    assert setup.inbox.drain() == (
        DeliveryReport(
            (InteractionOutcome(1, "deferred"), InteractionOutcome(2, "deferred"))
        ),
    )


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


def test_a_failing_offer_propagates(setup: _Setup) -> None:
    def explode(item: Interaction, now: float) -> tuple[InteractionOutcome, ...]:
        msg = "offer failure"
        raise RuntimeError(msg)

    applier = OutboxApplier(
        outbox=setup.outbox,
        inbox=setup.inbox,
        send=lambda g, m, n: None,
        offer=explode,
        terminal=MagicMock(),
        screenshots=MagicMock(),
    )
    setup.outbox.post(Interaction(1, HUB.wire_token, _CLICK))
    with pytest.raises(RuntimeError, match="offer failure"):
        applier.apply(0.0)


def test_a_terminal_request_goes_to_the_terminal_link(setup: _Setup) -> None:
    request = HubTerminalRequest(HUB, TerminalWanted(4))
    setup.outbox.post(request)
    setup.applier.apply(0.0)
    setup.terminal.apply.assert_called_once_with(request)


def test_a_captured_screenshot_goes_to_the_screenshot_encoder(setup: _Setup) -> None:
    asked = QueryRequest(id=1, method="screenshot")
    captured = ScreenshotCaptured(
        ClientGeneration(1), asked, RawFrame(1, 1, bytes(4)).labelled(1, "Blue")
    )
    setup.outbox.post(captured)
    setup.applier.apply(0.0)
    setup.screenshots.submit.assert_called_once_with(captured)
    setup.terminal.apply.assert_not_called()
