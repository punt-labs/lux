"""TableState — the record a table keeps between frames."""

from __future__ import annotations

from punt_lux.display.replica.table_state import TableState, TableStates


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
        table.save_sort(((1, False),))
        assert table.saved_sort.within(2) == ((1, False),)


class TestTableStates:
    def test_state_for_returns_the_same_record_per_id(self) -> None:
        states = TableStates()
        assert states.state_for("t") is states.state_for("t")

    def test_discard_drops_only_that_table(self) -> None:
        states = TableStates()
        kept = states.state_for("kept")
        gone = states.state_for("gone")
        states.discard("gone")
        assert (states.state_for("kept"), states.state_for("gone")) == (
            kept,
            states.state_for("gone"),
        )
        assert states.state_for("gone") is not gone

    def test_clear_drops_every_record(self) -> None:
        states = TableStates()
        first = states.state_for("t")
        states.clear()
        assert states.state_for("t") is not first
