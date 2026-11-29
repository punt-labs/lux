"""FrameTiming -- everything the Display times about a frame, from three events."""

from __future__ import annotations

from typing import Self, final

from punt_lux.display.frame_meter import FrameMeter
from punt_lux.display.paint_telemetry import PaintClock, PaintTelemetry

__all__ = ["FrameTiming"]


@final
class FrameTiming:
    """Time scenes to their first paint and frames to their swap interval.

    Both timers answer to the same three events: a scene arrived, a scene was
    drawn, a swap completed. The frame turn reports those events here and does
    not know which timer wants which.
    """

    _paint_clock: PaintClock
    _meter: FrameMeter
    __slots__ = ("_meter", "_paint_clock")

    def __new__(cls, *, paint_clock: PaintClock, meter: FrameMeter) -> Self:
        self = super().__new__(cls)
        self._paint_clock = paint_clock
        self._meter = meter
        return self

    @classmethod
    def standard(cls) -> Self:
        """Build the Display's own paint clock and frame meter."""
        return cls(paint_clock=PaintClock(), meter=FrameMeter.standard())

    def scene_received(self, scene_id: str) -> None:
        """Start the paint clock on a scene that has just arrived."""
        self._paint_clock.received(scene_id)

    def scene_painted(self, scene_id: str) -> None:
        """Note that a scene was drawn this frame: its swap is the one to time."""
        self._paint_clock.painted(scene_id)

    def swapped(self) -> None:
        """Close the frame: record its interval and report the scenes it painted."""
        self._meter.swapped()
        PaintTelemetry.report_swap(self._paint_clock)

    def perf_report(self) -> dict[str, float | int]:
        """Return the frame meter's readout for the last minute."""
        return self._meter.report()
