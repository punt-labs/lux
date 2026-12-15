"""``ParkedWaits`` -- the FIFO of waits parked on one inbox."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator

import pytest

from punt_lux.hub.admitted_message import AdmittedMessage
from punt_lux.hub.parked_waits import ParkedWaits
from punt_lux.wire.model.messages.observer import ObserverMessage


@pytest.fixture
def loop() -> Iterator[asyncio.AbstractEventLoop]:
    event_loop = asyncio.new_event_loop()
    yield event_loop
    event_loop.close()


def _admit(sequence: int = 0) -> AdmittedMessage:
    return AdmittedMessage(sequence, ObserverMessage(topic="t", payload={}))


def test_park_registers_waits_in_order(loop: asyncio.AbstractEventLoop) -> None:
    waits = ParkedWaits()

    waits.park(loop)
    waits.park(loop)

    assert len(waits) == 2


def test_hand_goes_to_the_first_parked_wait_only(
    loop: asyncio.AbstractEventLoop,
) -> None:
    waits = ParkedWaits()
    first = waits.park(loop)
    second = waits.park(loop)
    admitted = _admit()

    assert waits.hand(admitted)

    assert first.take_message() is admitted
    assert second.take_message() is None
    assert len(waits) == 1


def test_hand_with_no_parked_wait_reports_false() -> None:
    assert not ParkedWaits().hand(_admit())


def test_hand_skips_a_wait_whose_loop_has_closed(
    loop: asyncio.AbstractEventLoop,
) -> None:
    waits = ParkedWaits()
    dead = asyncio.new_event_loop()
    waits.park(dead)
    dead.close()
    live = waits.park(loop)
    admitted = _admit()

    assert waits.hand(admitted)

    assert live.take_message() is admitted
    assert len(waits) == 0


def test_discard_removes_a_wait_and_is_idempotent(
    loop: asyncio.AbstractEventLoop,
) -> None:
    waits = ParkedWaits()
    waiter = waits.park(loop)

    waits.discard(waiter)
    waits.discard(waiter)

    assert len(waits) == 0


def test_end_all_ends_every_wait_and_empties_the_registry(
    loop: asyncio.AbstractEventLoop,
) -> None:
    waits = ParkedWaits()
    first = waits.park(loop)
    second = waits.park(loop)

    waits.end_all()

    assert first.is_ended
    assert second.is_ended
    assert len(waits) == 0
