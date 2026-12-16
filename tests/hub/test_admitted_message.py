"""``AdmittedMessage`` -- a message with its place in publication order."""

from __future__ import annotations

from punt_lux.hub.admitted_message import AdmittedMessage
from punt_lux.wire.model.messages.observer import ObserverMessage


def test_it_carries_its_sequence_and_message() -> None:
    message = ObserverMessage(topic="t", payload={})

    admitted = AdmittedMessage(3, message)

    assert admitted.sequence == 3
    assert admitted.message is message


def test_two_admissions_of_one_message_at_one_place_are_equal() -> None:
    message = ObserverMessage(topic="t", payload={})

    assert AdmittedMessage(1, message) == AdmittedMessage(1, message)
    assert AdmittedMessage(1, message) != AdmittedMessage(2, message)
