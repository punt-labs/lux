"""FrameWindow -- the last minute of frame intervals, bounded in age and size."""

from __future__ import annotations

import pytest

from punt_lux.display.frame_window import FrameWindow


def _filled(*intervals_ms: float, start: float = 0.0, step: float = 0.1) -> FrameWindow:
    window = FrameWindow()
    for i, interval in enumerate(intervals_ms):
        window.record(start + i * step, interval, slow=False, idle=False)
    return window


class TestPercentile:
    def test_nearest_rank_over_the_window(self) -> None:
        window = _filled(*(float(n) for n in range(1, 101)))

        assert window.percentile(50, now=10.0) == 50.0
        assert window.percentile(95, now=10.0) == 95.0
        assert window.percentile(99, now=10.0) == 99.0
        assert window.percentile(100, now=10.0) == 100.0

    def test_an_empty_window_reports_zero(self) -> None:
        assert FrameWindow().percentile(99, now=0.0) == 0.0

    def test_a_percentile_outside_zero_to_hundred_is_refused(self) -> None:
        with pytest.raises(ValueError, match="percentile"):
            FrameWindow().percentile(101, now=0.0)


class TestAging:
    def test_samples_older_than_the_window_do_not_count(self) -> None:
        window = FrameWindow()
        window.record(0.0, 500.0, slow=True, idle=False)
        window.record(100.0, 16.0, slow=False, idle=False)

        summary = window.summary(now=100.0)

        assert summary.frames == 1
        assert summary.max_ms == 16.0
        assert summary.slow_frames == 0

    def test_storage_is_bounded_when_frames_arrive_faster_than_they_age(self) -> None:
        window = FrameWindow()
        for i in range(FrameWindow.MAX_SAMPLES * 2):
            window.record(i * 1e-6, 1.0, slow=False, idle=False)

        assert window.summary(now=1.0).frames == FrameWindow.MAX_SAMPLES


class TestSummary:
    def test_counts_the_frames_recorded_slow(self) -> None:
        window = FrameWindow()
        window.record(1.0, 16.0, slow=False, idle=False)
        window.record(2.0, 80.0, slow=True, idle=False)
        window.record(3.0, 90.0, slow=True, idle=False)

        summary = window.summary(now=3.0)

        assert (summary.frames, summary.slow_frames) == (3, 2)
        assert summary.max_ms == 90.0

    def test_payload_names_every_field_the_readout_reports(self) -> None:
        payload = _filled(10.0, 20.0).summary(now=1.0).to_payload()

        assert payload == {
            "window_seconds": FrameWindow.WINDOW_SECONDS,
            "frames": 2,
            "p50_ms": 10.0,
            "p95_ms": 20.0,
            "p99_ms": 20.0,
            "max_ms": 20.0,
            "slow_frames": 0,
            "fluid_threshold_ms": FrameWindow.FLUID_MS,
            "has_active_time": True,
            "fluid_active_pct": 100.0,
            "below_active_pct": 0.0,
            "idle_window_pct": 0.0,
            "fps_per_second": [2],
        }


class TestTimeWeightedShares:
    def test_a_long_stall_weighs_by_its_duration_not_as_one_frame(self) -> None:
        window = FrameWindow()
        # 50 fluid frames of 10 ms (0.5 s) and one 500 ms stall: 99 frames in
        # 100 are fluid, but only half the time is.
        for i in range(50):
            window.record(1.0 + i * 0.01, 10.0, slow=False, idle=False)
        window.record(2.0, 500.0, slow=True, idle=False)

        summary = window.summary(now=2.0)

        assert summary.fluid_active_pct == pytest.approx(50.0)
        assert summary.below_active_pct == pytest.approx(50.0)

    def test_a_frame_exactly_at_the_threshold_is_fluid(self) -> None:
        window = FrameWindow()
        window.record(1.0, FrameWindow.FLUID_MS, slow=False, idle=False)

        assert window.summary(now=1.0).fluid_active_pct == pytest.approx(100.0)

    def test_idle_frames_are_their_own_share_and_never_count_as_below(self) -> None:
        window = FrameWindow()
        window.record(1.0, 10.0, slow=False, idle=False)
        for i in range(3):
            window.record(2.0 + i, 33.3, slow=False, idle=True)

        summary = window.summary(now=5.0)

        # 10 ms active, 99.9 ms idle: the idle share is of window time.
        assert summary.idle_window_pct == pytest.approx(99.9 / 109.9 * 100)
        assert summary.has_active_time
        assert summary.fluid_active_pct == pytest.approx(100.0)
        assert summary.below_active_pct == pytest.approx(0.0)

    def test_with_no_active_time_neither_active_share_is_claimed(self) -> None:
        window = FrameWindow()
        window.record(1.0, 33.3, slow=False, idle=True)

        summary = window.summary(now=1.0)

        assert not summary.has_active_time
        assert (summary.fluid_active_pct, summary.below_active_pct) == (0.0, 0.0)
        assert summary.idle_window_pct == pytest.approx(100.0)

    def test_an_empty_window_claims_no_share(self) -> None:
        summary = FrameWindow().summary(now=0.0)

        assert summary.idle_window_pct == 0.0


class TestFpsPerSecond:
    def test_counts_the_frames_in_each_whole_second_oldest_first(self) -> None:
        window = FrameWindow()
        for at in (10.1, 10.5, 10.9, 11.2, 13.0, 13.4):
            window.record(at, 10.0, slow=False, idle=False)

        series = window.summary(now=14.5).fps_per_second

        # Whole seconds 10, 11, 12, 13 are complete at 14.5; 12 had no frame.
        assert series[-4:] == (3, 1, 0, 2)

    def test_a_second_with_no_frames_reads_zero_not_absent(self) -> None:
        window = FrameWindow()
        window.record(10.2, 10.0, slow=False, idle=False)
        window.record(15.2, 10.0, slow=False, idle=False)

        series = window.summary(now=16.0).fps_per_second

        assert series[-6:] == (1, 0, 0, 0, 0, 1)

    def test_the_current_partial_second_is_not_reported(self) -> None:
        window = FrameWindow()
        window.record(20.1, 10.0, slow=False, idle=False)

        assert window.summary(now=20.5).fps_per_second == ()

    def test_the_series_never_exceeds_the_window(self) -> None:
        window = FrameWindow()
        for second in range(100):
            window.record(float(second) + 0.5, 10.0, slow=False, idle=False)

        series = window.summary(now=100.0).fps_per_second

        assert len(series) == int(FrameWindow.WINDOW_SECONDS)
