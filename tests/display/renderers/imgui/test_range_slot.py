"""RangeSlot reads and writes one record of axis ranges in widget state."""

from __future__ import annotations

import math

from punt_lux.display.renderers.imgui.range_slot import RangeSlot
from punt_lux.display.replica.table_states import TableStates
from punt_lux.display.replica.widget_state import WidgetState

_KEY = "p:slot"
_DEFAULT = (-1.0, 5.0)
_X, _Y = 0, 2


def _slot(state: WidgetState | None = None) -> tuple[RangeSlot, WidgetState]:
    state = state or WidgetState(TableStates())
    return RangeSlot(state, _KEY), state


class TestRead:
    def test_an_absent_slot_reads_the_default(self) -> None:
        slot, _ = _slot()
        assert slot.read(_X, _DEFAULT) == _DEFAULT

    def test_a_corrupt_slot_reads_the_default(self) -> None:
        slot, state = _slot()
        state.set(_KEY, "garbage")
        assert slot.read(_X, _DEFAULT) == _DEFAULT

    def test_a_slot_of_the_wrong_length_reads_the_default(self) -> None:
        slot, state = _slot()
        state.set(_KEY, (0.0, 1.0))
        assert slot.read(_X, _DEFAULT) == _DEFAULT

    def test_a_slot_of_non_numbers_reads_the_default(self) -> None:
        slot, state = _slot()
        state.set(_KEY, ("a", "b", "c", "d"))
        assert slot.read(_X, _DEFAULT) == _DEFAULT

    def test_a_slot_with_one_non_number_reads_the_default(self) -> None:
        slot, state = _slot()
        state.set(_KEY, (0.0, 1.0, None, 3.0))
        assert slot.read(_X, _DEFAULT) == _DEFAULT

    def test_writing_over_a_slot_of_non_numbers_replaces_it(self) -> None:
        slot, state = _slot()
        state.set(_KEY, ("a", "b", "c", "d"))
        slot.write((0.0, 1.0), (2.0, 3.0))
        assert state.get(_KEY) == (0.0, 1.0, 2.0, 3.0)

    def test_each_axis_reads_its_own_range(self) -> None:
        slot, _ = _slot()
        slot.write((0.0, 1.0), (2.0, 3.0))
        assert (slot.read(_X, _DEFAULT), slot.read(_Y, _DEFAULT)) == (
            (0.0, 1.0),
            (2.0, 3.0),
        )


class TestWrite:
    def test_an_invalid_axis_keeps_its_last_value(self) -> None:
        slot, _ = _slot()
        slot.write((0.0, 1.0), (2.0, 3.0))
        slot.write((4.0, 4.0), (5.0, 6.0))
        assert (slot.read(_X, _DEFAULT), slot.read(_Y, _DEFAULT)) == (
            (0.0, 1.0),
            (5.0, 6.0),
        )

    def test_an_invalid_axis_with_no_last_value_reads_the_default(self) -> None:
        slot, _ = _slot()
        slot.write((math.nan, 1.0), (2.0, 3.0))
        assert (slot.read(_X, _DEFAULT), slot.read(_Y, _DEFAULT)) == (
            _DEFAULT,
            (2.0, 3.0),
        )

    def test_both_axes_invalid_write_nothing(self) -> None:
        slot, state = _slot()
        slot.write((1.0, 1.0), (math.inf, 2.0))
        assert state.get(_KEY) is None

    def test_both_axes_invalid_leave_the_stored_record_alone(self) -> None:
        slot, state = _slot()
        slot.write((0.0, 1.0), (2.0, 3.0))
        stored = state.get(_KEY)
        slot.write((1.0, 1.0), (5.0, 4.0))
        assert state.get(_KEY) == stored

    def test_a_span_that_overflows_is_invalid(self) -> None:
        assert not RangeSlot.is_range((-1e308, 1e308))
