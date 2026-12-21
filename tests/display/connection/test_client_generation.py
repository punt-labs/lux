"""ClientGeneration and its mint: names that are never reused."""

from __future__ import annotations

import threading

from punt_lux.display.connection import ClientGeneration
from punt_lux.display.connection.client_generation import GenerationMint


class TestGenerationMint:
    def test_each_generation_is_new(self) -> None:
        mint = GenerationMint()
        minted = [mint.next() for _ in range(100)]
        assert len(set(minted)) == 100

    def test_generations_rise_in_accept_order(self) -> None:
        mint = GenerationMint()
        first, second = mint.next(), mint.next()
        assert first < second

    def test_two_mints_do_not_share_a_counter(self) -> None:
        assert GenerationMint().next() == GenerationMint().next()

    def test_a_closed_connections_number_is_not_reissued(self) -> None:
        mint = GenerationMint()
        seen = {mint.next() for _ in range(10)}
        assert mint.next() not in seen

    def test_the_mint_never_hands_out_the_orphan(self) -> None:
        mint = GenerationMint()
        assert ClientGeneration.orphan() not in {mint.next() for _ in range(50)}


class TestClientGeneration:
    def test_orphan_is_one_fixed_value(self) -> None:
        assert ClientGeneration.orphan() == ClientGeneration.orphan()

    def test_a_minted_generation_is_not_the_orphan(self) -> None:
        assert GenerationMint().next() != ClientGeneration.orphan()

    def test_equal_values_are_equal_and_hashable(self) -> None:
        assert {ClientGeneration(3), ClientGeneration(3)} == {ClientGeneration(3)}

    def test_it_prints_as_its_number(self) -> None:
        assert str(ClientGeneration(7)) == "7"

    def test_mints_from_two_threads_never_collide(self) -> None:
        mint = GenerationMint()
        taken: list[ClientGeneration] = []

        def take() -> None:
            taken.extend(mint.next() for _ in range(500))

        threads = [threading.Thread(target=take) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert len(set(taken)) == 2000
