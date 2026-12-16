"""TableStates — records keyed by ImGui table id, bounded by least recent use."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from punt_lux.display.replica.table_states import TableStates

if TYPE_CHECKING:
    import pytest


class TestTableStates:
    def test_state_for_returns_the_same_record_per_key(self) -> None:
        states = TableStates()
        assert states.state_for(7, 1) is states.state_for(7, 2)

    def test_different_keys_get_different_records(self) -> None:
        states = TableStates()
        assert states.state_for(7, 1) is not states.state_for(8, 1)


class TestTableStatesBound:
    def test_the_record_count_stays_within_capacity_across_frames(self) -> None:
        states = TableStates(capacity=3)
        for key in range(500):
            states.state_for(key, key)
        assert len(states) == 3

    def test_the_least_recently_used_record_is_evicted_first(self) -> None:
        states = TableStates(capacity=2)
        first = states.state_for(1, 1)
        states.state_for(2, 2)
        states.state_for(1, 3)
        states.state_for(3, 4)
        assert (states.take_evicted(), states.state_for(1, 5)) == ((2,), first)

    def test_evicted_keys_are_reported_once(self) -> None:
        states = TableStates(capacity=1)
        states.state_for(1, 1)
        states.state_for(2, 2)
        states.take_evicted()
        assert states.take_evicted() == ()


class TestMoreTablesInAFrameThanTheCapacity:
    def test_a_table_touched_this_frame_is_never_evicted(self) -> None:
        states = TableStates(capacity=2)
        for key in (1, 2, 3):
            states.state_for(key, 1)
        assert (len(states), states.take_evicted()) == (3, ())

    def test_the_overflow_is_logged_once_at_warning(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        states = TableStates(capacity=2)
        with caplog.at_level(logging.WARNING):
            for frame in (1, 2):
                for key in (1, 2, 3, 4):
                    states.state_for(key, frame)
        assert [r.levelno for r in caplog.records] == [logging.WARNING]

    def test_records_untouched_this_frame_are_evicted_back_to_capacity(self) -> None:
        states = TableStates(capacity=2)
        for key in (1, 2, 3):
            states.state_for(key, 1)
        states.state_for(4, 2)
        assert (len(states), states.take_evicted()) == (2, (1, 2))
