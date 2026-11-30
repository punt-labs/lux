"""PerfReadout -- the words and the chart series for one frame summary."""

from __future__ import annotations

from typing import ClassVar, Self, final

from punt_lux.display.frame_window import FrameSummary

__all__ = ["PerfReadout"]


@final
class PerfReadout:
    """What the Performance window shows about one :class:`FrameSummary`.

    Holds the summary and answers every question the window asks of it, so the
    window draws and this decides what there is to draw. No ImGui is touched, so
    the text and the series are testable on their own.
    """

    NO_FRAMES: ClassVar[str] = "No frames have been recorded yet."
    # The tallest bar leaves a tenth of the plot above it, so a peak is not
    # clipped by the frame of the chart.
    _HEADROOM: ClassVar[float] = 1.15

    _summary: FrameSummary
    __slots__ = ("_summary",)

    def __new__(cls, summary: FrameSummary) -> Self:
        self = super().__new__(cls)
        self._summary = summary
        return self

    @classmethod
    def nothing(cls) -> Self:
        """Return the readout of a window that has seen no frames."""
        return cls(
            FrameSummary(
                window_seconds=0.0,
                frames=0,
                p50_ms=0.0,
                p95_ms=0.0,
                p99_ms=0.0,
                max_ms=0.0,
                slow_frames=0,
                fluid_threshold_ms=0.0,
                fluid_active_pct=0.0,
                below_active_pct=0.0,
                idle_window_pct=0.0,
                fps_per_second=(),
            )
        )

    @property
    def is_empty(self) -> bool:
        """Return whether there is no second of frames to report."""
        return not self._summary.fps_per_second

    def lines(self) -> tuple[str, ...]:
        """Return the text lines, or one plain line when there are no frames."""
        if self.is_empty:
            return (self.NO_FRAMES,)
        return (self._headline(), self._percentiles(), self._fluidity())

    def seconds_ago(self) -> tuple[float, ...]:
        """Return each charted second as a negative offset, oldest first, -1 last."""
        count = len(self._summary.fps_per_second)
        return tuple(float(-(count - i)) for i in range(count))

    def fps(self) -> tuple[float, ...]:
        """Return the frames counted in each charted second, oldest first."""
        return tuple(float(n) for n in self._summary.fps_per_second)

    def y_max(self) -> float:
        """Return the top of the chart's fps axis, which always starts at 0."""
        return max(max(self.fps(), default=0.0), 1.0) * self._HEADROOM

    def _headline(self) -> str:
        s = self._summary
        return (
            f"{s.fps_per_second[-1]} fps now · "
            f"{s.frames:,} frames in the last {s.window_seconds:g} s"
        )

    def _percentiles(self) -> str:
        s = self._summary
        return (
            f"p50 {s.p50_ms:.1f} ms · p95 {s.p95_ms:.1f} ms · "
            f"p99 {s.p99_ms:.1f} ms · max {s.max_ms:.1f} ms"
        )

    def _fluidity(self) -> str:
        s = self._summary
        noun = "slow frame" if s.slow_frames == 1 else "slow frames"
        return (
            f"{s.fluid_active_pct:.1f}% of active time fluid "
            f"(≤ {s.fluid_threshold_ms:g} ms) · "
            f"{s.slow_frames} {noun} · {s.idle_window_pct:.0f}% idle"
        )
