"""TableStates — records keyed by ImGui table id, bounded by least recent use."""

from __future__ import annotations

from punt_lux.display.replica.table_states import TableStates


class TestTableStates:
    def test_state_for_returns_the_same_record_per_key(self) -> None:
        states = TableStates()
        assert states.state_for(7) is states.state_for(7)

    def test_different_keys_get_different_records(self) -> None:
        states = TableStates()
        assert states.state_for(7) is not states.state_for(8)


class TestTableStatesBound:
    def test_the_record_count_stays_within_capacity(self) -> None:
        states = TableStates(capacity=3)
        for key in range(500):
            states.state_for(key)
        assert len(states) == 3

    def test_the_least_recently_used_record_is_evicted_first(self) -> None:
        states = TableStates(capacity=2)
        first = states.state_for(1)
        states.state_for(2)
        states.state_for(1)
        states.state_for(3)
        assert (states.take_evicted(), states.state_for(1)) == ((2,), first)

    def test_evicted_keys_are_reported_once(self) -> None:
        states = TableStates(capacity=1)
        states.state_for(1)
        states.state_for(2)
        states.take_evicted()
        assert states.take_evicted() == ()
