"""FrameWindow -- the last minute of frame intervals, bounded in age and size."""

from __future__ import annotations

import pytest

from punt_lux.display.frame_window import FrameWindow


def _filled(*intervals_ms: float, start: float = 0.0, step: float = 0.1) -> FrameWindow:
    window = FrameWindow()
    for i, interval in enumerate(intervals_ms):
        window.record(start + i * step, interval, slow=False)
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
        window.record(0.0, 500.0, slow=True)
        window.record(100.0, 16.0, slow=False)

        summary = window.summary(now=100.0)

        assert summary.frames == 1
        assert summary.max_ms == 16.0
        assert summary.slow_frames == 0

    def test_storage_is_bounded_when_frames_arrive_faster_than_they_age(self) -> None:
        window = FrameWindow()
        for i in range(FrameWindow.MAX_SAMPLES * 2):
            window.record(i * 1e-6, 1.0, slow=False)

        assert window.summary(now=1.0).frames == FrameWindow.MAX_SAMPLES


class TestSummary:
    def test_counts_the_frames_recorded_slow(self) -> None:
        window = FrameWindow()
        window.record(1.0, 16.0, slow=False)
        window.record(2.0, 80.0, slow=True)
        window.record(3.0, 90.0, slow=True)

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
        }
