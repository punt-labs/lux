"""FrameTiming -- one owner for the paint clock and the frame meter."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import Mock

from punt_lux.display.frame_meter import FrameMeter
from punt_lux.display.frame_timing import FrameTiming
from punt_lux.display.paint_clock import PaintClock

if TYPE_CHECKING:
    import pytest


def _timing(ticks: list[float]) -> FrameTiming:
    readings = iter(ticks)
    return FrameTiming(
        paint_clock=PaintClock(clock=lambda: next(readings)),
        meter=FrameMeter(
            clock=lambda: 10.0, idle_interval_ms=lambda: 33.3, is_idling=lambda: False
        ),
    )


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


def test_the_perf_report_is_the_meters_readout() -> None:
    timing = _timing([])

    assert timing.perf_report()["frames"] == 0
