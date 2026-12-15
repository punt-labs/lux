"""``BoundedQueue`` -- bounded admission, ordered restore and drain."""

from __future__ import annotations

import logging

import pytest

from punt_lux.hub.admitted_message import AdmittedMessage
from punt_lux.hub.bounded_queue import BoundedQueue
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.messages.observer import ObserverMessage

_CONN = ConnectionId("bounded-queue-test")


def _admit(sequence: int) -> AdmittedMessage:
    return AdmittedMessage(sequence, ObserverMessage(topic=f"t{sequence}", payload={}))


def _topics(queue: BoundedQueue) -> list[str]:
    return [message.topic for message in queue.drain()]


@pytest.mark.parametrize("capacity", [0, -1])
def test_a_non_positive_capacity_is_rejected(capacity: int) -> None:
    with pytest.raises(ValueError, match=str(capacity)):
        BoundedQueue(_CONN, capacity)


def test_append_keeps_arrival_order_under_capacity() -> None:
    queue = BoundedQueue(_CONN, 3)
    for sequence in range(3):
        queue.append(_admit(sequence))

    assert _topics(queue) == ["t0", "t1", "t2"]


def test_append_to_a_full_queue_drops_and_logs_the_oldest(
    caplog: pytest.LogCaptureFixture,
) -> None:
    queue = BoundedQueue(_CONN, 2)
    for sequence in range(3):
        queue.append(_admit(sequence))

    with caplog.at_level(logging.WARNING):
        queue.append(_admit(3))

    assert _topics(queue) == ["t2", "t3"]
    assert "dropping undelivered observer message on 't1'" in caplog.text


def test_popleft_returns_the_oldest_admitted_message() -> None:
    queue = BoundedQueue(_CONN, 2)
    queue.append(_admit(7))
    queue.append(_admit(8))

    assert queue.popleft().sequence == 7
    assert len(queue) == 1


def test_restore_returns_a_message_to_its_publication_place() -> None:
    queue = BoundedQueue(_CONN, 4)
    queue.append(_admit(2))
    queue.append(_admit(4))

    queue.restore(_admit(3))
    queue.restore(_admit(1))

    assert _topics(queue) == ["t1", "t2", "t3", "t4"]


def test_restore_over_capacity_evicts_the_newest_and_keeps_the_returned(
    caplog: pytest.LogCaptureFixture,
) -> None:
    queue = BoundedQueue(_CONN, 2)
    queue.append(_admit(2))
    queue.append(_admit(3))

    with caplog.at_level(logging.WARNING):
        queue.restore(_admit(1))

    assert _topics(queue) == ["t1", "t2"]
    assert "dropping undelivered observer message on 't3'" in caplog.text


def test_drain_empties_the_queue() -> None:
    queue = BoundedQueue(_CONN, 2)
    queue.append(_admit(0))

    queue.drain()

    assert len(queue) == 0
    assert queue.drain() == ()
