"""FpsSeries -- the chart's arrays and axis spans, with no ImGui."""

from __future__ import annotations

import dataclasses

import pytest

from punt_lux.display.perf_series import FpsSeries


class TestTheSeries:
    def test_x_counts_seconds_ago_oldest_left_and_ends_at_minus_one(self) -> None:
        assert FpsSeries.of((120, 119, 118)).x_data.tolist() == [-3.0, -2.0, -1.0]

    def test_y_is_the_frames_of_each_second_in_the_same_order(self) -> None:
        assert FpsSeries.of((120, 119, 118)).y_data.tolist() == [120.0, 119.0, 118.0]

    def test_a_stalled_second_stays_in_the_series_as_zero(self) -> None:
        assert FpsSeries.of((120, 0, 118)).y_data.tolist() == [120.0, 0.0, 118.0]

    def test_the_y_axis_has_headroom_above_the_peak(self) -> None:
        assert FpsSeries.of((120, 119, 118)).y_max > 120.0

    def test_no_seconds_is_falsy_and_still_has_an_axis_top(self) -> None:
        series = FpsSeries.of(())

        assert not series
        assert series.y_max > 1.0

    def test_the_arrays_are_float64_and_built_once(self) -> None:
        series = FpsSeries.of((120, 119, 118))

        assert series.x_data.dtype == "float64"
        assert series.x_data.tolist() == [-3.0, -2.0, -1.0]
        assert series.y_data.tolist() == [120.0, 119.0, 118.0]

    def test_it_is_a_frozen_value(self) -> None:
        series = FpsSeries.of((1,))

        with pytest.raises(dataclasses.FrozenInstanceError):
            series.y_max = 5.0  # type: ignore[misc]  # proving it is frozen


class TestTheXSpan:
    def test_a_positioned_binding_spans_the_seconds(self) -> None:
        assert FpsSeries.of((1, 2, 3)).x_limits(positioned=True) == (-4.0, 0.0)

    def test_an_unpositioned_binding_spans_the_bar_indices(self) -> None:
        assert FpsSeries.of((1, 2, 3)).x_limits(positioned=False) == (-0.5, 2.5)
