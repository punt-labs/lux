"""PerfReadout -- the words for one frame summary."""

from __future__ import annotations

from typing import ClassVar, Self, final

from punt_lux.display.frame_window import FrameSummary

__all__ = ["PerfReadout"]


@final
class PerfReadout:
    """What the Performance window shows about one :class:`FrameSummary`.

    The text lines are worked out once, when the readout is built (about once a
    second), so drawing a frame only reads them. No ImGui is touched, so the text
    is testable on its own.
    """

    NO_FRAMES: ClassVar[str] = "No frames have been recorded yet."

    _summary: FrameSummary
    _lines: tuple[str, ...]
    __slots__ = ("_lines", "_summary")

    def __new__(cls, summary: FrameSummary) -> Self:
        self = super().__new__(cls)
        self._summary = summary
        self._lines = self._compose()
        return self

    @property
    def is_empty(self) -> bool:
        """Return whether the window has recorded no frames at all."""
        return self._summary.frames == 0

    def lines(self) -> tuple[str, ...]:
        """Return the text lines, or one plain line when there are no frames."""
        return self._lines

    def _compose(self) -> tuple[str, ...]:
        if self.is_empty:
            return (self.NO_FRAMES,)
        return (self._headline(), self._percentiles(), self._fluidity())

    def _headline(self) -> str:
        total = self._total()
        if not self._summary.fps_per_second:
            return f"{total} · no whole second to chart yet"
        return f"{self._fps_now()} · {total}"

    def _fps_now(self) -> str:
        return f"{self._summary.fps_per_second[-1]} fps now"

    def _total(self) -> str:
        s = self._summary
        return f"{s.frames:,} frames in the last {s.window_seconds:g} s"

    def _percentiles(self) -> str:
        s = self._summary
        return (
            f"p50 {s.p50_ms:.1f} ms · p95 {s.p95_ms:.1f} ms · "
            f"p99 {s.p99_ms:.1f} ms · max {s.max_ms:.1f} ms"
        )

    def _fluidity(self) -> str:
        s = self._summary
        if not s.has_active_time:
            return (
                f"No active frames in the last {s.window_seconds:g} s · "
                f"{s.idle_window_pct:.0f}% idle"
            )
        return (
            f"{s.fluid_active_pct:.1f}% of active time fluid "
            f"(≤ {s.fluid_threshold_ms:g} ms) · "
            f"{self._slow()} · {s.idle_window_pct:.0f}% idle"
        )

    def _slow(self) -> str:
        count = self._summary.slow_frames
        return f"{count} slow frame" if count == 1 else f"{count} slow frames"
