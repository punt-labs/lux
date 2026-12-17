"""Measuring the real monitor never raises, whatever the machine has attached."""

from __future__ import annotations

from punt_lux.display.monitor_work_area import MonitorWorkArea


def test_unknown_area_is_empty() -> None:
    area = MonitorWorkArea.unknown()
    assert (area.width, area.height) == (0, 0)


def test_point_inside_the_area_is_contained() -> None:
    area = MonitorWorkArea(1920, 1080, 1920, 0)
    assert area.contains(2000, 10)
    assert not area.contains(100, 10)
    assert not area.contains(1920, 1080)


def test_every_monitor_measures_without_raising() -> None:
    assert all(m.width >= 0 for m in MonitorWorkArea.all_monitors())


def test_primary_monitor_measures_without_raising() -> None:
    area = MonitorWorkArea.primary()
    assert area.width >= 0
    assert area.height >= 0
