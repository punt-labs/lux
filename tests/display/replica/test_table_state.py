"""TableState — the record a table keeps between frames."""

from __future__ import annotations

from punt_lux.display.replica.saved_sort import SavedSort
from punt_lux.display.replica.table_state import TableState, TableStates

_COLUMNS = ("A", "B")


class TestRecordWidths:
    def test_the_first_record_is_adopted_not_a_change(self) -> None:
        assert TableState().record_widths((1.0, 3.0)) is False

    def test_the_same_widths_are_not_a_change(self) -> None:
        table = TableState()
        table.record_widths((1.0, 3.0))
        assert table.record_widths((1.0, 3.0)) is False

    def test_different_widths_are_a_change(self) -> None:
        table = TableState()
        table.record_widths((1.0, 3.0))
        assert table.record_widths((2.0, 3.0)) is True

    def test_widths_removed_after_being_supplied_are_a_change(self) -> None:
        table = TableState()
        table.record_widths((1.0, 3.0))
        assert table.record_widths(()) is True

    def test_empty_widths_recorded_first_are_not_a_change(self) -> None:
        assert TableState().record_widths(()) is False


class TestReset:
    def test_a_new_record_has_no_reset_pending(self) -> None:
        assert TableState().is_reset_pending is False

    def test_arming_then_running_the_reset_clears_the_flag(self) -> None:
        table = TableState()
        table.arm_reset()
        assert table.is_reset_pending is True
        table.reset_ran()
        assert table.is_reset_pending is False


class TestSavedSort:
    def test_a_new_record_has_no_saved_sort(self) -> None:
        assert TableState().saved_sort.is_saved is False

    def test_a_saved_sort_is_carried(self) -> None:
        table = TableState()
        table.save_sort(SavedSort.from_live(((1, False),), _COLUMNS))
        assert table.saved_sort.within(_COLUMNS) == ((1, False),)


class TestForget:
    def test_it_drops_widths_reset_and_sort(self) -> None:
        table = TableState()
        table.record_widths((1.0, 3.0))
        table.arm_reset()
        table.save_sort(SavedSort.from_live(((1, False),), _COLUMNS))
        table.forget()
        assert (
            table.record_widths((2.0, 2.0)),
            table.is_reset_pending,
            table.saved_sort.is_saved,
        ) == (False, False, False)


class TestTableStates:
    def test_state_for_returns_the_same_record_per_key(self) -> None:
        states = TableStates()
        assert states.state_for(7) is states.state_for(7)

    def test_different_keys_get_different_records(self) -> None:
        states = TableStates()
        assert states.state_for(7) is not states.state_for(8)
