"""FrameTiming -- everything the Display times about a frame, from three events."""

from __future__ import annotations

from typing import Self, final

from punt_lux.display.frame_meter import FrameMeter
from punt_lux.display.paint_telemetry import PaintClock, PaintTelemetry
from punt_lux.display.stall_log import StallLog

__all__ = ["FrameTiming"]


@final
class FrameTiming:
    """Time scenes to their first paint and frames to their swap interval.

    The timers answer to the same three events: a scene arrived, a scene was
    drawn, a swap completed. The frame turn reports those events here and does
    not know which timer wants which.
    """

    _paint_clock: PaintClock
    _meter: FrameMeter
    _stalls: StallLog
    __slots__ = ("_meter", "_paint_clock", "_stalls")

    def __new__(
        cls, *, paint_clock: PaintClock, meter: FrameMeter, stalls: StallLog
    ) -> Self:
        self = super().__new__(cls)
        self._paint_clock = paint_clock
        self._meter = meter
        self._stalls = stalls
        return self

    @classmethod
    def standard(cls, meter: FrameMeter) -> Self:
        """Build the Display's own paint clock around the shared frame *meter*."""
        return cls(paint_clock=PaintClock(), meter=meter, stalls=StallLog.standard())

    def scene_received(self, scene_id: str) -> None:
        """Start the paint clock on a scene that has just arrived."""
        self._paint_clock.received(scene_id)

    def scene_painted(self, scene_id: str) -> None:
        """Note that a scene was drawn this frame: its swap is the one to time."""
        self._paint_clock.painted(scene_id)

    def swapped(self) -> None:
        """Close the frame: record its interval, any stall, and its painted scenes."""
        self._meter.swapped()
        self._stalls.swapped()
        PaintTelemetry.report_swap(self._paint_clock)
