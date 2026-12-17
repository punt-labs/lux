"""The window reopens where the user left it; the default rule only fills the gap."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from imgui_bundle import hello_imgui

from punt_lux.display.monitor_work_area import MonitorWorkArea
from punt_lux.display.window_geometry_keeper import WindowGeometryKeeper

if TYPE_CHECKING:
    from pathlib import Path

LAPTOP = (MonitorWorkArea(2560, 1400),)


def _geometry(keeper: WindowGeometryKeeper) -> hello_imgui.WindowGeometry:
    params = hello_imgui.RunnerParams()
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
        hello_imgui, "get_glfw_window_address", lambda: 1, raising=False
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
    assert geometry.position_mode == hello_imgui.WindowPositionMode.from_coords


def test_a_saved_position_off_every_monitor_keeps_the_size_and_centres(
    tmp_path: Path,
) -> None:
    _save(tmp_path / "window.json", 5000, 4000, 900, 700)
    geometry = _geometry(WindowGeometryKeeper(tmp_path / "window.json", LAPTOP))
    assert tuple(geometry.size) == (900, 700)
    assert geometry.position_mode == hello_imgui.WindowPositionMode.monitor_center


@pytest.mark.parametrize("content", ["not json", '{"x": 1}', '{"x": "a"}'])
def test_an_unreadable_save_falls_back_to_the_default(
    tmp_path: Path, content: str
) -> None:
    (tmp_path / "window.json").write_text(content)
    geometry = _geometry(WindowGeometryKeeper(tmp_path / "window.json", LAPTOP))
    assert geometry.position_mode == hello_imgui.WindowPositionMode.monitor_center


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
