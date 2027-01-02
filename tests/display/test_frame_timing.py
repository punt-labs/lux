"""FrameTiming -- one owner for the paint clock and the frame meter."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING
from unittest.mock import Mock

from punt_lux.display.frame_meter import FrameMeter
from punt_lux.display.frame_timing import FrameTiming
from punt_lux.display.paint_clock import PaintClock
from punt_lux.display.stall_log import StallLog
from punt_lux.display.thread_usage import ProcessUsage, ThreadUsage, UsageReading

if TYPE_CHECKING:
    import pytest


def _timing(ticks: list[float], stalls: StallLog | None = None) -> FrameTiming:
    readings = iter(ticks)
    return FrameTiming(
        paint_clock=PaintClock(clock=lambda: next(readings)),
        meter=FrameMeter(
            clock=lambda: 10.0, idle_interval_ms=lambda: 33.3, is_idling=lambda: False
        ),
        stalls=stalls or StallLog.standard(),
    )


def test_a_swap_is_watched_for_a_stall(caplog: pytest.LogCaptureFixture) -> None:
    now = iter((1.0, 9.0))
    idle = UsageReading(ThreadUsage(0.0, 0.0, 0), ProcessUsage(0.0, 0))
    stalls = StallLog(clock=lambda: next(now), read_usage=lambda: idle)
    timing = _timing([0.0, 0.0], stalls)
    caplog.set_level(logging.INFO, logger="punt_lux.display.stall_log")

    timing.swapped()
    timing.swapped()

    assert "no buffer swap for 8.0 s" in caplog.text


def test_a_swap_feeds_the_meter_and_reports_the_scenes_it_painted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    record = Mock()
    monkeypatch.setattr("punt_lux.display.paint_telemetry.record_first_paint", record)
    timing = _timing([0.0, 0.25])

    timing.scene_received("s1")
    timing.scene_painted("s1")
    timing.swapped()

    record.assert_called_once_with(250.0)


def test_a_scene_never_painted_is_not_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    record = Mock()
    monkeypatch.setattr("punt_lux.display.paint_telemetry.record_first_paint", record)
    timing = _timing([0.0, 0.25])

    timing.scene_received("s1")
    timing.swapped()

    record.assert_not_called()
