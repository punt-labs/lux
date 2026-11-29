"""TimeShares -- a frame weighs its duration, and idle time is its own share."""

from __future__ import annotations

import pytest

from punt_lux.display.frame_shares import TimeShares


def test_a_long_frame_weighs_its_duration() -> None:
    shares = TimeShares.of([10.0] * 50 + [500.0], [], fluid_ms=20.0)

    assert shares.fluid_active_pct == pytest.approx(50.0)
    assert shares.below_active_pct == pytest.approx(50.0)


def test_a_frame_at_the_threshold_is_fluid() -> None:
    assert TimeShares.of([20.0], [], 20.0).fluid_active_pct == pytest.approx(100.0)


def test_idle_is_a_share_of_the_whole_window() -> None:
    shares = TimeShares.of([10.0], [90.0], 20.0)

    assert shares.idle_window_pct == pytest.approx(90.0)
    assert shares.fluid_active_pct == pytest.approx(100.0)


def test_no_time_claims_no_share() -> None:
    assert TimeShares.of([], [], 20.0) == TimeShares(0.0, 0.0, 0.0)
