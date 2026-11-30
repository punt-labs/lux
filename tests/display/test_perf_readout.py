"""PerfReadout -- what the Performance window says and charts, with no ImGui."""

from __future__ import annotations

import dataclasses

from punt_lux.display.frame_window import FrameSummary
from punt_lux.display.perf_readout import PerfReadout


def _summary(**overrides: object) -> FrameSummary:
    base = FrameSummary(
        window_seconds=60.0,
        frames=7115,
        p50_ms=8.3,
        p95_ms=10.6,
        p99_ms=13.3,
        max_ms=41.5,
        slow_frames=0,
        fluid_threshold_ms=20.0,
        fluid_active_pct=99.4,
        below_active_pct=0.6,
        idle_window_pct=0.0,
        fps_per_second=(120, 119, 118),
    )
    return dataclasses.replace(base, **overrides)  # type: ignore[arg-type]  # builder


class TestTheLines:
    def test_the_headline_gives_the_latest_second_and_the_window_total(self) -> None:
        lines = PerfReadout(_summary()).lines()

        assert lines[0] == "118 fps now · 7,115 frames in the last 60 s"

    def test_the_percentile_line_reads_every_quantile(self) -> None:
        lines = PerfReadout(_summary()).lines()

        assert lines[1] == ("p50 8.3 ms · p95 10.6 ms · p99 13.3 ms · max 41.5 ms")

    def test_the_fluid_line_reads_the_threshold_from_the_summary(self) -> None:
        lines = PerfReadout(_summary(fluid_threshold_ms=16.7)).lines()

        assert lines[2] == (
            "99.4% of active time fluid (≤ 16.7 ms) · 0 slow frames · 0% idle"
        )

    def test_one_slow_frame_is_singular(self) -> None:
        lines = PerfReadout(_summary(slow_frames=1)).lines()

        assert "1 slow frame " in lines[2]

    def test_a_summary_with_no_frames_says_so_plainly(self) -> None:
        empty = _summary(frames=0, fps_per_second=())

        assert PerfReadout(empty).lines() == ("No frames have been recorded yet.",)

    def test_the_nothing_readout_says_the_same(self) -> None:
        assert PerfReadout.nothing().lines() == ("No frames have been recorded yet.",)


class TestTheChart:
    def test_x_counts_seconds_ago_oldest_left_and_ends_at_minus_one(self) -> None:
        readout = PerfReadout(_summary())

        assert readout.seconds_ago() == (-3.0, -2.0, -1.0)

    def test_y_is_the_frames_of_each_second_in_the_same_order(self) -> None:
        readout = PerfReadout(_summary())

        assert readout.fps() == (120.0, 119.0, 118.0)

    def test_a_stalled_second_stays_in_the_series_as_zero(self) -> None:
        readout = PerfReadout(_summary(fps_per_second=(120, 0, 118)))

        assert readout.fps() == (120.0, 0.0, 118.0)

    def test_the_y_axis_has_headroom_above_the_peak(self) -> None:
        assert PerfReadout(_summary()).y_max() > 120.0

    def test_an_empty_readout_has_no_chart(self) -> None:
        readout = PerfReadout.nothing()

        assert readout.is_empty
        assert readout.fps() == ()
