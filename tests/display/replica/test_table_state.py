"""TableState — the record a table keeps between frames."""

from __future__ import annotations

from punt_lux.display.replica.table_state import TableState

_COLUMNS = ("A", "B")


class TestRecordWidths:
    def test_the_first_record_is_adopted_not_a_change(self) -> None:
        assert TableState().note_declared((1.0, 3.0), _COLUMNS) is False

    def test_the_same_widths_are_not_a_change(self) -> None:
        table = TableState()
        table.note_declared((1.0, 3.0), _COLUMNS)
        assert table.note_declared((1.0, 3.0), _COLUMNS) is False

    def test_different_widths_are_a_change(self) -> None:
        table = TableState()
        table.note_declared((1.0, 3.0), _COLUMNS)
        assert table.note_declared((2.0, 3.0), _COLUMNS) is True

    def test_widths_removed_after_being_supplied_are_a_change(self) -> None:
        table = TableState()
        table.note_declared((1.0, 3.0), _COLUMNS)
        assert table.note_declared((), _COLUMNS) is True

    def test_empty_widths_recorded_first_are_not_a_change(self) -> None:
        assert TableState().note_declared((), _COLUMNS) is False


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
        assert TableState().sort_within(_COLUMNS) == ()

    def test_a_saved_sort_is_carried(self) -> None:
        table = TableState()
        table.save_sort(((1, False),), _COLUMNS)
        assert table.sort_within(_COLUMNS) == ((1, False),)


class TestForget:
    def test_it_drops_widths_reset_and_sort(self) -> None:
        table = TableState()
        table.note_declared((1.0, 3.0), _COLUMNS)
        table.arm_reset()
        table.save_sort(((1, False),), _COLUMNS)
        table.forget()
        assert (
            table.note_declared((2.0, 2.0), _COLUMNS),
            table.is_reset_pending,
            table.sort_within(_COLUMNS),
        ) == (False, False, ())


class TestLabelChange:
    def test_the_first_declaration_is_not_a_change(self) -> None:
        assert TableState().note_declared((), ("A", "B")) is False

    def test_the_same_labels_are_not_a_change(self) -> None:
        table = TableState()
        table.note_declared((), ("A", "B"))
        assert table.note_declared((), ("A", "B")) is False

    def test_reordered_labels_are_a_change(self) -> None:
        table = TableState()
        table.note_declared((), ("A", "B"))
        assert table.note_declared((), ("B", "A")) is True

    def test_a_label_change_is_noted_once(self) -> None:
        table = TableState()
        table.note_declared((), ("A", "B"))
        table.note_declared((), ("B", "A"))
        assert table.note_declared((), ("B", "A")) is False
