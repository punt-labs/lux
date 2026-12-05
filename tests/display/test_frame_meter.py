"""FrameMeter -- swap-to-swap intervals, and what counts as a slow frame."""

from __future__ import annotations

import pytest

from punt_lux.display.frame_meter import FrameMeter


class _Clock:
    """A clock the test sets, in seconds."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def _meter(
    clock: _Clock, idle_interval_ms: float = 33.3, *, idling: bool = False
) -> FrameMeter:
    return FrameMeter(
        clock=clock, idle_interval_ms=lambda: idle_interval_ms, is_idling=lambda: idling
    )


def test_the_first_swap_has_no_interval() -> None:
    clock = _Clock()
    meter = _meter(clock)

    meter.swapped()

    assert meter.summary().frames == 0


def test_each_later_swap_records_the_time_since_the_one_before() -> None:
    clock = _Clock()
    meter = _meter(clock)
    meter.swapped()
    for step in (0.016, 0.017, 0.040):
        clock.now += step
        meter.swapped()

    summary = meter.summary()

    assert summary.frames == 3
    assert summary.max_ms == pytest.approx(40.0)
    assert summary.p50_ms == pytest.approx(17.0)


def test_a_frame_past_the_slow_threshold_is_counted_slow() -> None:
    clock = _Clock()
    meter = _meter(clock)
    meter.swapped()
    for step in (0.016, 0.060, 0.016):
        clock.now += step
        meter.swapped()

    assert meter.summary().slow_frames == 1


def test_idle_paced_frames_are_not_slow_at_the_default_idle_rate() -> None:
    clock = _Clock()
    meter = _meter(clock, idle_interval_ms=33.3)
    meter.swapped()
    for _ in range(10):
        clock.now += 0.0333
        meter.swapped()

    assert meter.summary().slow_frames == 0


def test_a_slow_user_chosen_idle_rate_does_not_make_every_frame_slow() -> None:
    clock = _Clock()
    meter = _meter(clock, idle_interval_ms=200.0)
    meter.swapped()
    for _ in range(10):
        clock.now += 0.200
        meter.swapped()

    assert meter.summary().slow_frames == 0


def test_frames_swapped_while_idling_are_the_idle_share() -> None:
    clock = _Clock()
    idle = _meter(clock, idling=True)
    idle.swapped()
    for _ in range(5):
        clock.now += 0.0333
        idle.swapped()

    report = idle.summary().to_payload()

    assert report["idle_window_pct"] == pytest.approx(100.0)
    assert report["has_active_time"] is False


def test_active_frames_over_the_fluid_threshold_are_below() -> None:
    clock = _Clock()
    meter = _meter(clock)
    meter.swapped()
    for step in (0.010, 0.030):
        clock.now += step
        meter.swapped()

    report = meter.summary().to_payload()

    assert report["fluid_active_pct"] == pytest.approx(25.0)
    assert report["below_active_pct"] == pytest.approx(75.0)
