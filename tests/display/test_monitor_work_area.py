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


def _measure(probe: str) -> str:
    # Starting GLFW leaves native macOS threads running. Keep them out of
    # the pytest process that later forks real terminal children.
    result = subprocess.run(
        [sys.executable, "-c", probe],
        stdout=subprocess.PIPE,
        text=True,
        check=True,
        timeout=30,
    )
    return result.stdout.strip()


def test_real_monitors_measure_without_raising() -> None:
    probe = """
from imgui_bundle import hello_imgui
from punt_lux.display.monitor_work_area import MonitorWorkArea

for area in (*MonitorWorkArea.all_monitors(), MonitorWorkArea.primary()):
    print(area.width, area.height)
"""
    measurements = _measure(probe).splitlines()
    assert measurements  # At least the primary, even when its area is unknown.
    for measurement in measurements:
        width, height = map(int, measurement.split())
        assert width >= 0
        assert height >= 0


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
    assert _measure(probe) == "1"
