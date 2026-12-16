"""MeasuredFitWidth: unmeasured is zero, and a measure replaces the last."""

from __future__ import annotations

from punt_lux.display.replica.measured_fit_width import MeasuredFitWidth
from punt_lux.display.replica.table_state import TableState


class TestMeasuredFitWidth:
    def test_it_is_zero_before_the_first_measure(self) -> None:
        assert MeasuredFitWidth().pixels == 0.0

    def test_a_measure_is_remembered(self) -> None:
        fit = MeasuredFitWidth()
        fit.record(247.0)
        assert fit.pixels == 247.0

    def test_a_later_measure_replaces_the_earlier(self) -> None:
        fit = MeasuredFitWidth()
        fit.record(247.0)
        fit.record(180.0)
        assert fit.pixels == 180.0

    def test_a_table_state_forgets_its_measure(self) -> None:
        state = TableState()
        state.fit.record(247.0)
        state.forget()
        assert state.fit.pixels == 0.0
