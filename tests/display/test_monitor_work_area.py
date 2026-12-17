"""Measuring the real monitor never raises, whatever the machine has attached."""

from __future__ import annotations

import subprocess
import sys

import pytest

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


@pytest.mark.skipif(
    sys.platform != "linux",
    reason="mapped libraries are read from /proc, which only Linux has (PL-2236)",
)
def test_measuring_maps_no_second_copy_of_libglfw() -> None:
    probe = (
        "from imgui_bundle import hello_imgui\n"
        "from punt_lux.display.monitor_work_area import MonitorWorkArea\n"
        "MonitorWorkArea.primary()\n"
        "MonitorWorkArea.all_monitors()\n"
        "mapped = {l.split()[-1] for l in open('/proc/self/maps') if 'libglfw' in l}\n"
        "print(len(mapped))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", probe], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == "1"
