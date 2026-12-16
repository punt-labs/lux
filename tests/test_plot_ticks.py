"""WholeNumberTicks places whole-number ticks on a round step inside a range."""

from __future__ import annotations

import math

from punt_lux.wire.model.elements.plot_ticks import WholeNumberTicks

_TICKS = WholeNumberTicks(limit=8)


class TestWholeNumberTicks:
    def test_a_small_range_ticks_every_whole_number(self) -> None:
        assert _TICKS.values(0.0, 4.0) == (0.0, 1.0, 2.0, 3.0, 4.0)

    def test_a_wide_range_ticks_on_a_round_step(self) -> None:
        assert _TICKS.values(0.0, 400.0) == (
            0.0,
            50.0,
            100.0,
            150.0,
            200.0,
            250.0,
            300.0,
            350.0,
            400.0,
        )

    def test_the_ticks_stay_inside_the_range(self) -> None:
        assert _TICKS.values(0.5, 3.5) == (1.0, 2.0, 3.0)

    def test_a_range_holding_no_whole_number_has_no_ticks(self) -> None:
        assert _TICKS.values(1.2, 1.8) == ()

    def test_an_infinite_bound_has_no_ticks(self) -> None:
        assert _TICKS.values(0.0, math.inf) == ()

    def test_a_nan_bound_has_no_ticks(self) -> None:
        assert _TICKS.values(math.nan, 1.0) == ()

    def test_a_span_that_overflows_has_no_ticks(self) -> None:
        assert _TICKS.values(-1.7e308, 1.7e308) == ()

    def test_a_huge_finite_span_ticks_without_error(self) -> None:
        assert len(_TICKS.values(-1e300, 1e300)) <= 10
