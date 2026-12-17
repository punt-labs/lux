"""The window opens at a share of the monitor's usable area, never below the floor."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from punt_lux.display.default_window_size import DefaultWindowSize
from punt_lux.display.monitor_work_area import MonitorWorkArea
from punt_lux.display.setup import DisplaySetup
from punt_lux.display.window_chrome import WindowChrome

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path


@pytest.fixture(autouse=True)
def laptop_monitor(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Keep tests off the real monitor and home: no glfw call, nothing saved."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(
        MonitorWorkArea, "primary", classmethod(lambda _c: MonitorWorkArea(1440, 840))
    )
    monkeypatch.setattr(MonitorWorkArea, "all_monitors", classmethod(lambda _c: ()))


def _origin_at(x: int, y: int) -> staticmethod[[], tuple[int, int]]:
    """Return a stand-in for the window's origin: the window sits at ``(x, y)``."""

    def origin() -> tuple[int, int]:
        return x, y

    return staticmethod(origin)


@pytest.mark.parametrize(
    ("work_area", "expected"),
    [
        ((2560, 1400), (1792, 1120)),
        ((3840, 2100), (2688, 1680)),
        ((1920, 1050), (1344, 840)),
        # 70% x 80% of a laptop is below the floor, so the floor wins.
        ((1440, 840), (1200, 800)),
        # Each dimension is clamped on its own.
        ((2560, 900), (1792, 800)),
        # A monitor that could not be measured still gets a usable window.
        ((0, 0), (1200, 800)),
    ],
)
def test_size_is_seventy_by_eighty_percent_with_a_floor(
    work_area: tuple[int, int], expected: tuple[int, int]
) -> None:
    rule = DefaultWindowSize.for_work_area(MonitorWorkArea(*work_area))
    assert rule.size() == expected


def test_first_run_params_use_the_monitor_work_area(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        MonitorWorkArea, "primary", classmethod(lambda _c: MonitorWorkArea(2560, 1400))
    )
    geometry = DisplaySetup.parameters().app_window_params.window_geometry
    assert tuple(geometry.size) == (1792, 1120)


def test_first_run_window_is_centred_on_its_monitor() -> None:
    geometry = DisplaySetup.parameters().app_window_params.window_geometry
    assert int(geometry.position_mode) == int(
        type(geometry.position_mode).monitor_center
    )


def test_size_is_measured_in_screen_coordinates() -> None:
    geometry = DisplaySetup.parameters().app_window_params.window_geometry
    assert geometry.window_size_measure_mode.name == "screen_coords"


def test_the_window_placement_is_kept_current_every_frame() -> None:
    callbacks = DisplaySetup.parameters().callbacks
    assert callbacks.post_new_frame.__self__.__class__.__name__ == (
        "WindowGeometryKeeper"
    )


def test_reset_size_uses_the_same_rule_as_startup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        MonitorWorkArea, "primary", classmethod(lambda _c: MonitorWorkArea(2560, 1400))
    )
    monkeypatch.setattr(WindowChrome, "_window_origin", _origin_at(10, 10))
    resized: list[Sequence[int]] = []
    monkeypatch.setattr(
        "punt_lux.display.window_chrome.hello_imgui.change_window_size",
        resized.append,
    )
    WindowChrome().reset_size()
    startup = DisplaySetup.parameters().app_window_params.window_geometry.size
    assert [tuple(resized[0])] == [tuple(startup)]


@pytest.mark.parametrize(
    ("work_area", "expected"),
    [
        # A work area under the floor caps the window: it never exceeds the screen.
        ((1000, 600), (1000, 600)),
        ((1100, 1400), (1100, 1120)),
        ((2560, 700), (1792, 700)),
    ],
)
def test_the_floor_never_exceeds_the_work_area(
    work_area: tuple[int, int], expected: tuple[int, int]
) -> None:
    rule = DefaultWindowSize.for_work_area(MonitorWorkArea(*work_area))
    assert rule.size() == expected


def test_the_monitor_containing_a_point_is_the_one_measured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    left, right = (
        MonitorWorkArea(1920, 1080, 0, 0),
        MonitorWorkArea(3840, 2100, 1920, 0),
    )
    monkeypatch.setattr(
        MonitorWorkArea, "all_monitors", classmethod(lambda _c: (left, right))
    )
    assert MonitorWorkArea.containing(2500, 300) is right


def test_a_point_on_no_monitor_falls_back_to_the_primary() -> None:
    assert MonitorWorkArea.containing(-9000, -9000).width == 1440


def test_reset_size_follows_the_monitor_the_window_is_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    right = MonitorWorkArea(3840, 2100, 1920, 0)
    monkeypatch.setattr(
        MonitorWorkArea, "all_monitors", classmethod(lambda _c: (right,))
    )
    monkeypatch.setattr(WindowChrome, "_window_origin", _origin_at(2500, 300))
    resized: list[Sequence[int]] = []
    monkeypatch.setattr(
        "punt_lux.display.window_chrome.hello_imgui.change_window_size",
        resized.append,
    )
    WindowChrome().reset_size()
    assert [tuple(resized[0])] == [(2688, 1680)]
