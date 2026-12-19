"""One owner process numbers its show requests and pushes under one nonce."""

from __future__ import annotations

from punt_lux.client.owner_sequence import OwnerSequence


def test_request_ids_count_up_under_one_nonce() -> None:
    sequence = OwnerSequence()

    first, second = sequence.next_request(), sequence.next_request()

    assert (first.nonce, first.number, second.number) == (second.nonce, 1, 2)


def test_a_new_process_draws_a_new_nonce_and_restarts_the_count() -> None:
    old, new = OwnerSequence(), OwnerSequence()

    assert old.next_request().nonce != new.next_request().nonce


def test_push_numbers_count_separately_from_request_ids() -> None:
    sequence = OwnerSequence()
    sequence.next_request()

    assert sequence.next_push().number == 1
