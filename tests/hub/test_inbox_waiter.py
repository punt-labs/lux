"""``RecvWaiter`` -- one parked wait: hand-off, end and take-back."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterator

import pytest

from punt_lux.hub.admitted_message import AdmittedMessage
from punt_lux.hub.inbox_waiter import RecvWaiter
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.messages.observer import ObserverMessage

_CONN = ConnectionId("inbox-waiter-test")


@pytest.fixture
def loop() -> Iterator[asyncio.AbstractEventLoop]:
    event_loop = asyncio.new_event_loop()
    yield event_loop
    event_loop.close()


def _admit(sequence: int = 0) -> AdmittedMessage:
    return AdmittedMessage(sequence, ObserverMessage(topic="t", payload={}))


def _spin(loop: asyncio.AbstractEventLoop) -> None:
    loop.run_until_complete(asyncio.sleep(0))


def test_a_new_waiter_is_neither_woken_nor_ended(
    loop: asyncio.AbstractEventLoop,
) -> None:
    waiter = RecvWaiter(loop, _CONN)

    assert not waiter.woken.done()
    assert not waiter.is_ended
    assert waiter.take_delivery() is None


def test_hand_wakes_the_waiter_and_delivers_the_message_once(
    loop: asyncio.AbstractEventLoop,
) -> None:
    waiter = RecvWaiter(loop, _CONN)
    admitted = _admit()

    assert waiter.hand(admitted)
    _spin(loop)

    assert waiter.woken.done()
    assert waiter.take_delivery() is admitted.message
    assert waiter.take_delivery() is None


def test_take_message_returns_the_admitted_message_then_none(
    loop: asyncio.AbstractEventLoop,
) -> None:
    waiter = RecvWaiter(loop, _CONN)
    admitted = _admit(5)
    waiter.hand(admitted)

    assert waiter.take_message() is admitted
    assert waiter.take_message() is None


def test_hand_to_a_closed_loop_fails_and_keeps_nothing() -> None:
    loop = asyncio.new_event_loop()
    waiter = RecvWaiter(loop, _CONN)
    loop.close()

    assert not waiter.hand(_admit())
    assert waiter.take_message() is None


def test_hand_to_a_closed_loop_logs_the_connection(
    caplog: pytest.LogCaptureFixture,
) -> None:
    loop = asyncio.new_event_loop()
    waiter = RecvWaiter(loop, _CONN)
    loop.close()

    with caplog.at_level(logging.WARNING):
        waiter.hand(_admit())

    [record] = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert str(_CONN) in record.getMessage()
    assert "event loop has closed" in record.getMessage()


def test_end_marks_the_waiter_ended_and_empty(
    loop: asyncio.AbstractEventLoop,
) -> None:
    waiter = RecvWaiter(loop, _CONN)

    waiter.end()
    _spin(loop)

    assert waiter.is_ended
    assert waiter.is_ended_empty()
    assert waiter.woken.done()


def test_a_waiter_handed_a_message_before_the_end_is_not_ended_empty(
    loop: asyncio.AbstractEventLoop,
) -> None:
    waiter = RecvWaiter(loop, _CONN)
    waiter.hand(_admit())

    waiter.end()

    assert waiter.is_ended
    assert not waiter.is_ended_empty()
