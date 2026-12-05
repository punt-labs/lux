"""DeathQueue -- deaths wait oldest first, are taken once, and may go back."""

from __future__ import annotations

import logging
import threading
from typing import TYPE_CHECKING

from punt_lux.hub.death_queue import DeathQueue
from punt_lux.hub.dial_death import DialDeath
from punt_lux.wire.model.ids import SceneId

if TYPE_CHECKING:
    import pytest


def _death(name: str) -> DialDeath:
    return DialDeath(frozenset({SceneId(name)}), "pair-1", "display")


class TestTheOrderDeathsComeOut:
    def test_they_come_out_oldest_first_and_each_once(self) -> None:
        queue = DeathQueue()
        queue.queue(_death("a"))
        queue.queue(_death("b"))

        assert [queue.take(), queue.take(), queue.take()] == [
            _death("a"),
            _death("b"),
            None,
        ]

    def test_a_death_put_back_is_the_next_one_taken(self) -> None:
        queue = DeathQueue()
        queue.queue(_death("a"))
        queue.queue(_death("b"))
        first = queue.take()
        assert first is not None

        queue.put_back(first)

        assert [queue.take(), queue.take()] == [_death("a"), _death("b")]

    def test_a_death_queued_while_another_is_out_still_comes_after_it(self) -> None:
        queue = DeathQueue()
        queue.queue(_death("a"))
        taken = queue.take()
        assert taken is not None
        queue.queue(_death("b"))

        queue.put_back(taken)

        assert [queue.take(), queue.take()] == [_death("a"), _death("b")]


class TestAQueueThatGrows:
    def test_past_the_warning_mark_every_death_is_kept_and_it_says_so(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        queue = DeathQueue()

        with caplog.at_level(logging.WARNING):
            for turn in range(70):
                queue.queue(_death(f"s{turn}"))

        kept = []
        while (death := queue.take()) is not None:
            kept.append(death)
        assert len(kept) == 70
        assert "wait to be charged" in caplog.text


def _left_by(name: str, connection_id: str) -> DialDeath:
    return DialDeath(
        frozenset({SceneId(name)}), "pair-1", "unresponsive", connection_id
    )


class TestWithdraw:
    def test_it_removes_only_the_unresponsive_deaths_of_that_dial(self) -> None:
        queue = DeathQueue()
        mine, other = _left_by("a", "c1"), _left_by("b", "c2")
        ended = DialDeath(frozenset({SceneId("c")}), "pair-1", "display", "c1")
        for death in (mine, other, ended):
            queue.queue(death)

        withdrawn = queue.withdraw("c1")

        assert withdrawn == (mine,)
        assert [queue.take(), queue.take(), queue.take()] == [other, ended, None]

    def test_withdrawing_nothing_returns_nothing(self) -> None:
        assert DeathQueue().withdraw("c1") == ()

    def test_a_death_put_back_while_one_is_withdrawn_is_not_lost(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        queue = DeathQueue()
        mine, returned = _left_by("a", "c1"), _left_by("b", "c2")
        queue.queue(mine)
        inside, go = threading.Event(), threading.Event()
        real = DialDeath.left_unresponsive_by

        def blocked(death: DialDeath, connection_id: str) -> bool:
            inside.set()  # the scan is under way: hold it here
            assert go.wait(timeout=5), "the withdrawal was never released"
            return real(death, connection_id)

        monkeypatch.setattr(DialDeath, "left_unresponsive_by", blocked)
        outcome: list[tuple[DialDeath, ...]] = []
        withdrawer = threading.Thread(
            target=lambda: outcome.append(queue.withdraw("c1"))
        )
        withdrawer.start()
        assert inside.wait(timeout=5)
        putter = threading.Thread(target=queue.put_back, args=(returned,))
        putter.start()
        go.set()
        withdrawer.join(timeout=5)
        putter.join(timeout=5)

        assert outcome == [(mine,)]
        assert queue.take() == returned  # put back during the scan, never dropped
        assert queue.take() is None
