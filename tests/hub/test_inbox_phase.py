"""``OpenInbox`` and ``ClosedInbox`` -- the two phases of an inbox."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterator

import pytest

from punt_lux.hub.inbox_closed_error import InboxClosedError
from punt_lux.hub.inbox_phase import ClosedInbox, OpenInbox
from punt_lux.hub.inbox_waiter import RecvWaiter
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.messages.observer import ObserverMessage

_CONN = ConnectionId("inbox-phase-test")


def _msg(topic: str) -> ObserverMessage:
    return ObserverMessage(topic=topic, payload={})


@pytest.fixture
def loop() -> Iterator[asyncio.AbstractEventLoop]:
    event_loop = asyncio.new_event_loop()
    yield event_loop
    event_loop.close()


def _park(phase: OpenInbox, loop: asyncio.AbstractEventLoop) -> RecvWaiter:
    async def park() -> RecvWaiter | ObserverMessage | None:
        return phase.poll_or_park(1.0)

    parked = loop.run_until_complete(park())
    assert isinstance(parked, RecvWaiter)
    return parked


def test_an_admitted_message_is_polled_in_arrival_order() -> None:
    phase = OpenInbox(_CONN, 4)
    phase.admit(_msg("a"))
    phase.admit(_msg("b"))

    assert phase.depth() == 2
    first = phase.poll_or_park(0.0)
    second = phase.poll_or_park(0.0)
    assert isinstance(first, ObserverMessage)
    assert isinstance(second, ObserverMessage)
    assert [first.topic, second.topic] == ["a", "b"]


def test_polling_an_empty_inbox_with_no_timeout_reports_none() -> None:
    assert OpenInbox(_CONN, 4).poll_or_park(0.0) is None


def test_a_message_is_handed_to_a_parked_wait_not_queued(
    loop: asyncio.AbstractEventLoop,
) -> None:
    phase = OpenInbox(_CONN, 4)
    waiter = _park(phase, loop)

    phase.admit(_msg("a"))

    assert phase.depth() == 0
    assert phase.waiting() == 0
    delivered = phase.conclude(waiter)
    assert delivered is not None
    assert delivered.topic == "a"


def test_an_abandoned_wait_gives_its_message_back_in_publication_order(
    loop: asyncio.AbstractEventLoop,
) -> None:
    phase = OpenInbox(_CONN, 4)
    first = _park(phase, loop)
    second = _park(phase, loop)
    phase.admit(_msg("a"))
    phase.admit(_msg("b"))

    phase.abandon(first)
    phase.abandon(second)

    assert [m.topic for m in phase.drain()] == ["a", "b"]


def test_the_message_a_cancelled_wait_returns_survives_a_full_queue(
    loop: asyncio.AbstractEventLoop,
) -> None:
    phase = OpenInbox(_CONN, 1)
    first = _park(phase, loop)
    second = _park(phase, loop)
    phase.admit(_msg("older"))
    phase.admit(_msg("returned-newer"))

    phase.abandon(first)
    phase.abandon(second)

    assert [m.topic for m in phase.drain()] == ["returned-newer"]


def test_when_every_queued_message_was_handed_back_the_newest_of_them_is_evicted(
    loop: asyncio.AbstractEventLoop,
    caplog: pytest.LogCaptureFixture,
) -> None:
    phase = OpenInbox(_CONN, 2)
    waits = [_park(phase, loop) for _ in range(3)]
    for topic in ("a", "b", "c"):
        phase.admit(_msg(topic))
    phase.abandon(waits[0])
    phase.abandon(waits[1])

    with caplog.at_level(logging.WARNING):
        phase.abandon(waits[2])

    assert [m.topic for m in phase.drain()] == ["a", "c"]
    assert "dropping undelivered observer message on 'b'" in caplog.text


def test_an_abandoned_wait_hands_its_message_to_the_next_parked_wait(
    loop: asyncio.AbstractEventLoop,
) -> None:
    phase = OpenInbox(_CONN, 4)
    first = _park(phase, loop)
    second = _park(phase, loop)
    phase.admit(_msg("a"))

    phase.abandon(first)

    delivered = phase.conclude(second)
    assert delivered is not None
    assert delivered.topic == "a"


def test_closing_discards_the_queue_ends_parked_waits_and_yields_closed(
    loop: asyncio.AbstractEventLoop,
    caplog: pytest.LogCaptureFixture,
) -> None:
    queued_phase = OpenInbox(_CONN, 4)
    queued_phase.admit(_msg("first-queued"))
    queued_phase.admit(_msg("second-queued"))
    parked_phase = OpenInbox(_CONN, 4)
    parked = _park(parked_phase, loop)

    with caplog.at_level(logging.WARNING):
        closed = queued_phase.closed()
    parked_phase.closed()

    assert isinstance(closed, ClosedInbox)
    assert closed.depth() == 0
    assert parked.is_ended
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 2
    assert "first-queued" in warnings[0]
    assert "second-queued" in warnings[1]


def test_a_wait_ended_by_the_close_concludes_as_closed(
    loop: asyncio.AbstractEventLoop,
) -> None:
    phase = OpenInbox(_CONN, 4)
    waiter = _park(phase, loop)

    closed = phase.closed()

    with pytest.raises(InboxClosedError):
        closed.conclude(waiter)


def test_a_closed_inbox_refuses_a_new_wait() -> None:
    closed = OpenInbox(_CONN, 4).closed()

    with pytest.raises(InboxClosedError, match="is closed"):
        closed.poll_or_park(1.0)


def test_a_closed_inbox_drops_and_logs_what_it_is_offered(
    caplog: pytest.LogCaptureFixture,
) -> None:
    closed = OpenInbox(_CONN, 4).closed()

    with caplog.at_level(logging.WARNING):
        closed.admit(_msg("late"))

    assert "dropping undelivered observer message on 'late'" in caplog.text
    assert closed.drain() == ()
    assert closed.depth() == 0
    assert closed.waiting() == 0


def test_a_closed_inbox_logs_the_message_a_cancelled_wait_was_handed(
    loop: asyncio.AbstractEventLoop,
    caplog: pytest.LogCaptureFixture,
) -> None:
    phase = OpenInbox(_CONN, 4)
    waiter = _park(phase, loop)
    phase.admit(_msg("handed"))
    closed = phase.closed()

    with caplog.at_level(logging.WARNING):
        closed.abandon(waiter)

    assert "dropping undelivered observer message on 'handed'" in caplog.text


def test_closing_a_closed_inbox_is_idempotent() -> None:
    closed = OpenInbox(_CONN, 4).closed()

    assert closed.closed() is closed
