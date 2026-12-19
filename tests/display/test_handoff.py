"""Handoff: the render thread's end of the two queues it shares with connections."""

from __future__ import annotations

from punt_lux.display.connection.arrivals import ClientDeparted, ClientIdentified
from punt_lux.display.connection.client_generation import ClientGeneration
from punt_lux.display.connection.outbound import Interaction, Reply
from punt_lux.display.handoff import Handoff
from punt_lux.wire.model import PongMessage, RemoteEventHandlerInvocation
from punt_lux.wire.model.identity import HubId

_GEN = ClientGeneration(3)


def test_a_detached_handoff_has_nothing_to_drain() -> None:
    assert Handoff.detached().drain() == ()


def test_a_reply_waits_in_the_outbox_for_its_client() -> None:
    handoff = Handoff.detached()
    pong = PongMessage(ts=1.0, display_ts=2.0)

    handoff.reply(_GEN, pong)

    assert handoff.outbox.drain() == (Reply(_GEN, pong),)


def test_an_offered_interaction_names_its_key_and_hub() -> None:
    handoff = Handoff.detached()
    event = RemoteEventHandlerInvocation(element_id="b1", action="click", ts=1.0)

    handoff.offer(5, "hub\x1f1", event)

    assert handoff.outbox.drain() == (Interaction(5, "hub\x1f1", event),)


def test_arrivals_come_from_the_inbox_in_order() -> None:
    handoff = Handoff.detached()
    first = ClientIdentified(_GEN, HubId("a.invalid", 1))
    second = ClientDeparted(_GEN, None)
    handoff.inbox.post(first)
    handoff.inbox.post(second)

    assert handoff.drain() == (first, second)


def test_the_log_is_the_one_both_threads_write_into() -> None:
    handoff = Handoff.detached()

    handoff.log.record_error("error", "boom", "ctx")

    assert handoff.log.report("errors")["total_buffered"] == 1
