"""The window reopens where the user left it; the default rule only fills the gap."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import imgui_bundle
import pytest

from punt_lux.display.monitor_work_area import MonitorWorkArea
from punt_lux.display.window_geometry_keeper import WindowGeometryKeeper

if TYPE_CHECKING:
    from pathlib import Path

LAPTOP = (MonitorWorkArea(2560, 1400),)


def _geometry(keeper: WindowGeometryKeeper) -> imgui_bundle.hello_imgui.WindowGeometry:
    params = imgui_bundle.hello_imgui.RunnerParams()
    keeper.configure(params)
    return params.app_window_params.window_geometry


def _save(path: Path, x: int, y: int, width: int, height: int) -> None:
    path.write_text(json.dumps({"x": x, "y": y, "width": width, "height": height}))


class _LiveWindow:
    """Stands in for the native window GLFW reports on."""

    placement_now: tuple[int, int, int, int] = (0, 0, 0, 0)

    def __new__(cls, _address: int) -> _LiveWindow:
        return super().__new__(cls)

    def placement(self) -> tuple[int, int, int, int]:
        return type(self).placement_now


def _show_window_at(
    monkeypatch: pytest.MonkeyPatch, x: int, y: int, width: int, height: int
) -> None:
    monkeypatch.setattr(_LiveWindow, "placement_now", (x, y, width, height))
    monkeypatch.setattr(
        "punt_lux.display.window_geometry_keeper.GlfwWindow", _LiveWindow
    )
    monkeypatch.setattr(
        imgui_bundle.hello_imgui, "get_glfw_window_address", lambda: 1, raising=False
    )


def test_first_run_uses_the_screen_based_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        MonitorWorkArea, "primary", classmethod(lambda _c: MonitorWorkArea(2560, 1400))
    )
    geometry = _geometry(WindowGeometryKeeper(tmp_path / "window.json", LAPTOP))
    assert tuple(geometry.size) == (1792, 1120)


def test_a_saved_size_and_position_win_over_the_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        MonitorWorkArea, "primary", classmethod(lambda _c: MonitorWorkArea(2560, 1400))
    )
    _save(tmp_path / "window.json", 100, 60, 900, 700)
    geometry = _geometry(WindowGeometryKeeper(tmp_path / "window.json", LAPTOP))
    assert (tuple(geometry.size), tuple(geometry.position)) == (
        (900, 700),
        (100, 60),
    )
    assert (
        geometry.position_mode
        == imgui_bundle.hello_imgui.WindowPositionMode.from_coords
    )


def test_a_saved_position_off_every_monitor_keeps_the_size_and_centres(
    tmp_path: Path,
) -> None:
    _save(tmp_path / "window.json", 5000, 4000, 900, 700)
    geometry = _geometry(WindowGeometryKeeper(tmp_path / "window.json", LAPTOP))
    assert tuple(geometry.size) == (900, 700)
    assert (
        geometry.position_mode
        == imgui_bundle.hello_imgui.WindowPositionMode.monitor_center
    )


@pytest.mark.parametrize("content", ["not json", '{"x": 1}', '{"x": "a"}'])
def test_an_unreadable_save_falls_back_to_the_default(
    tmp_path: Path, content: str
) -> None:
    (tmp_path / "window.json").write_text(content)
    geometry = _geometry(WindowGeometryKeeper(tmp_path / "window.json", LAPTOP))
    assert (
        geometry.position_mode
        == imgui_bundle.hello_imgui.WindowPositionMode.monitor_center
    )


def test_a_saved_size_too_small_to_use_is_ignored(tmp_path: Path) -> None:
    _save(tmp_path / "window.json", 10, 10, 20, 20)
    geometry = _geometry(WindowGeometryKeeper(tmp_path / "window.json", LAPTOP))
    assert tuple(geometry.size) != (20, 20)


def test_placement_is_saved_once_it_holds_still(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = iter([10.0, 10.5, 11.6])
    monkeypatch.setattr("time.monotonic", lambda: next(clock))
    _show_window_at(monkeypatch, 40, 30, 1300, 850)
    path = tmp_path / "home" / "window.json"
    keeper = WindowGeometryKeeper(path, LAPTOP)

    keeper.remember_frame()  # first sighting starts the settle timer
    keeper.remember_frame()  # 0.5s: still settling
    assert not path.exists()
    keeper.remember_frame()  # 1.6s: held still, saved

    assert json.loads(path.read_text()) == {
        "x": 40,
        "y": 30,
        "width": 1300,
        "height": 850,
    }


def test_a_window_still_being_dragged_is_not_saved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = iter([10.0, 11.5, 13.0])
    monkeypatch.setattr("time.monotonic", lambda: next(clock))
    path = tmp_path / "window.json"
    keeper = WindowGeometryKeeper(path, LAPTOP)
    for width in (1000, 1010, 1020):
        monkeypatch.setattr(_LiveWindow, "placement_now", (0, 0, width, 800))
        _show_window_at(monkeypatch, 0, 0, width, 800)
        keeper.remember_frame()
    assert not path.exists()


def test_the_saved_placement_comes_back_on_the_next_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = iter([1.0, 3.0])
    monkeypatch.setattr("time.monotonic", lambda: next(clock))
    _show_window_at(monkeypatch, 40, 30, 1300, 850)
    path = tmp_path / "window.json"
    first_run = WindowGeometryKeeper(path, LAPTOP)
    first_run.remember_frame()
    first_run.remember_frame()

    geometry = _geometry(WindowGeometryKeeper(path, LAPTOP))
    assert (tuple(geometry.size), tuple(geometry.position)) == (
        (1300, 850),
        (40, 30),
    )


def test_a_saved_size_larger_than_the_screen_is_capped_to_its_work_area(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        MonitorWorkArea, "primary", classmethod(lambda _c: MonitorWorkArea(1366, 740))
    )
    _save(tmp_path / "window.json", 100, 60, 3000, 1900)
    small = (MonitorWorkArea(1366, 740),)
    geometry = _geometry(WindowGeometryKeeper(tmp_path / "window.json", small))
    assert tuple(geometry.size) == (1366, 740)


def test_the_cap_uses_the_monitor_holding_the_saved_position(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        MonitorWorkArea, "primary", classmethod(lambda _c: MonitorWorkArea(1366, 740))
    )
    _save(tmp_path / "window.json", 2000, 60, 3000, 1900)
    monitors = (MonitorWorkArea(1366, 740, 0, 0), MonitorWorkArea(2560, 1400, 1920, 0))
    geometry = _geometry(WindowGeometryKeeper(tmp_path / "window.json", monitors))
    assert tuple(geometry.size) == (2560, 1400)


def test_a_saved_size_that_fits_is_not_changed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        MonitorWorkArea, "primary", classmethod(lambda _c: MonitorWorkArea(2560, 1400))
    )
    _save(tmp_path / "window.json", 100, 60, 900, 700)
    geometry = _geometry(WindowGeometryKeeper(tmp_path / "window.json", LAPTOP))
    assert tuple(geometry.size) == (900, 700)


def test_capping_a_saved_size_is_logged(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr(
        MonitorWorkArea, "primary", classmethod(lambda _c: MonitorWorkArea(1366, 740))
    )
    _save(tmp_path / "window.json", 100, 60, 3000, 1900)
    with caplog.at_level("INFO"):
        _geometry(
            WindowGeometryKeeper(
                tmp_path / "window.json", (MonitorWorkArea(1366, 740),)
            )
        )
    assert [r.levelname for r in caplog.records if "window" in r.message] == ["INFO"]


class _BrokenWindow:
    """A native window whose geometry cannot be read."""

    reads = 0

    def __new__(cls, _address: int) -> _BrokenWindow:
        return super().__new__(cls)

    def placement(self) -> tuple[int, int, int, int]:
        type(self).reads += 1
        raise OSError("libglfw is gone")


def test_an_unreadable_window_stops_tracking_with_one_warning(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr(_BrokenWindow, "reads", 0)
    monkeypatch.setattr(
        "punt_lux.display.window_geometry_keeper.GlfwWindow", _BrokenWindow
    )
    monkeypatch.setattr(
        imgui_bundle.hello_imgui, "get_glfw_window_address", lambda: 1, raising=False
    )
    keeper = WindowGeometryKeeper(tmp_path / "window.json", LAPTOP)
    with caplog.at_level("WARNING"):
        for _ in range(5):
            keeper.remember_frame()
    assert (_BrokenWindow.reads, [r.levelname for r in caplog.records]) == (
        1,
        ["WARNING"],
    )


def test_a_corrupt_saved_geometry_names_the_reason_in_its_warning(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    (tmp_path / "window.json").write_text('{"x": "left"}')
    with caplog.at_level("WARNING"):
        WindowGeometryKeeper(tmp_path / "window.json", LAPTOP)
    assert "left" in caplog.records[0].getMessage()


def test_a_saved_window_overhanging_its_monitor_is_pulled_back_inside(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        MonitorWorkArea, "primary", classmethod(lambda _c: MonitorWorkArea(1366, 740))
    )
    _save(tmp_path / "window.json", 1200, 60, 900, 700)
    geometry = _geometry(
        WindowGeometryKeeper(tmp_path / "window.json", (MonitorWorkArea(1366, 740),))
    )
    assert tuple(geometry.position) == (466, 40)


def test_the_position_is_pulled_back_inside_a_monitor_that_is_not_at_the_origin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        MonitorWorkArea, "primary", classmethod(lambda _c: MonitorWorkArea(1366, 740))
    )
    _save(tmp_path / "window.json", 1930, 20, 900, 700)
    right = MonitorWorkArea(1366, 740, 1920, 0)
    geometry = _geometry(WindowGeometryKeeper(tmp_path / "window.json", (right,)))
    assert tuple(geometry.position) == (1930, 20)


def test_a_window_already_inside_its_monitor_keeps_its_position(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        MonitorWorkArea, "primary", classmethod(lambda _c: MonitorWorkArea(2560, 1400))
    )
    _save(tmp_path / "window.json", 100, 60, 900, 700)
    geometry = _geometry(WindowGeometryKeeper(tmp_path / "window.json", LAPTOP))
    assert tuple(geometry.position) == (100, 60)
