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
        has_active_time=True,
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


class TestAnIdleWindow:
    def _idle(self) -> PerfReadout:
        return PerfReadout(
            _summary(
                has_active_time=False,
                fluid_active_pct=0.0,
                below_active_pct=0.0,
                idle_window_pct=100.0,
            )
        )

    def test_no_active_time_is_not_reported_as_zero_percent_fluid(self) -> None:
        assert "0.0% of active time fluid" not in self._idle().lines()[2]

    def test_an_all_idle_window_says_so_plainly(self) -> None:
        assert self._idle().lines()[2] == (
            "No active frames in the last 60 s · 100% idle"
        )


class TestTheFirstSecond:
    def test_frames_without_a_whole_second_still_report_their_percentiles(
        self,
    ) -> None:
        readout = PerfReadout(_summary(frames=5, fps_per_second=()))

        assert not readout.is_empty
        assert "No frames" not in readout.lines()[0]
        assert readout.lines()[0].startswith("5 frames in the last 60 s")
        assert len(readout.lines()) == 3
