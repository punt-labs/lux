"""Dropping one floating frame on another, or on the desktop, only moves it."""

from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING, Any, Final, Literal
from unittest.mock import MagicMock

import pytest
from imgui_bundle import imgui

from punt_lux.display.dock_bar import DockBar
from punt_lux.display.dock_pill import DockPill
from punt_lux.display.setup import DisplaySetup
from tests.display.test_font_refit_real_imgui import (
    _ONE_INCH,
    _TABLE,
    _TEXT,
    _Desk,
    desk,
    pixels_per_inch,
    start,
    textures,
)

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

__all__ = ["desk", "pixels_per_inch", "start", "textures"]

type _Target = Literal["title-bar", "centre", "side", "desktop"]
_TARGETS: Final = ("title-bar", "centre", "side", "desktop")
_GRIP: Final = (60.0, 8.0)  # where on a title bar ``drag_title`` takes hold


def _pointer_over(desk: _Desk, target: _Target) -> tuple[float, float]:
    """Return where the pointer lets go: each is where ImGui offers a dock."""
    if target == "desktop":
        work = imgui.get_main_viewport()
        return (
            work.work_pos.x + work.work_size.x / 2,
            work.work_pos.y + work.work_size.y / 2,
        )
    x, y = desk.place("host")
    width, height = desk.size("host")
    if target == "title-bar":
        return x + width / 2, y + _GRIP[1]
    aside = 3.6 * imgui.get_font_size() if target == "side" else 0.0
    return round(x + width / 2 + aside), round(y + height / 2)


@_ONE_INCH
@pytest.mark.parametrize("target", _TARGETS)
def test_a_dropped_frame_floats_where_it_is_let_go(
    desk: _Desk, target: _Target
) -> None:
    imgui.get_io().mouse_double_click_time = 0.0  # the two drags are no double-click
    desk.show("host", _TABLE)
    desk.show("guest", _TEXT)
    host = desk.drag_title("host", (480.0, 500.0)), desk.size("host")
    size = desk.size("guest")
    pointer = _pointer_over(desk, target)
    drop = (pointer[0] - _GRIP[0], pointer[1] - _GRIP[1])

    desk.drag_title("guest", drop)
    desk.paint()

    docks = [desk.display.frame_window(f).dock_id for f in ("host", "guest")]
    assert docks == [0, 0]
    assert (desk.place("guest"), desk.size("guest")) == (drop, size)
    assert (desk.place("host"), desk.size("host")) == host


def _save_docked(
    start: Callable[[], _Desk],
    monkeypatch: pytest.MonkeyPatch,
    target: _Target,
    *minimized: str,
    moves_first: bool = True,
) -> str:
    """Drop one frame on another with docking on; return ImGui's own settings.

    With ``moves_first`` the frame dropped on has left the place it opened at.
    """
    painted = DisplaySetup.background

    def background_with_dock_space(imgui_module: object) -> None:
        painted(imgui_module)
        imgui.dock_space_over_viewport(
            flags=imgui.DockNodeFlags_.passthru_central_node.value
        )

    with monkeypatch.context() as docking:
        docking.setattr(DisplaySetup, "background", background_with_dock_space)
        desk = start()
        io = imgui.get_io()
        io.config_flags |= imgui.ConfigFlags_.docking_enable.value
        io.mouse_double_click_time = 0.0
        desk.show("host", _TABLE)
        desk.show("guest", _TEXT)
        if moves_first:
            desk.drag_title("host", (480.0, 500.0))
        pointer = _pointer_over(desk, target)
        desk.drag_title("guest", (pointer[0] - _GRIP[0], pointer[1] - _GRIP[1]))
        desk.paint()
        assert desk.display.frame_window("guest").dock_id
        for frame in minimized:
            desk.put_away(frame, "docked")
        return imgui.save_ini_settings_to_memory()


@_ONE_INCH
@pytest.mark.parametrize("target", _TARGETS)
def test_frames_saved_docked_open_as_floating_frames_on_screen(
    start: Callable[[], _Desk], monkeypatch: pytest.MonkeyPatch, target: _Target
) -> None:
    saved = _save_docked(start, monkeypatch, target)

    desk = start()
    imgui.load_ini_settings_from_memory(saved)
    desk.show("host", _TABLE)
    desk.show("guest", _TEXT)

    for frame in ("host", "guest"):
        window = desk.display.frame_window(frame)
        assert not window.dock_id
        assert window.active
        assert not window.hidden
        assert desk.place(frame) == desk.nearest_inside(frame, desk.place(frame))
    assert desk.place("host") != desk.place("guest")


@_ONE_INCH
def test_frames_saved_docked_open_apart_after_a_run_that_showed_neither(
    start: Callable[[], _Desk], monkeypatch: pytest.MonkeyPatch
) -> None:
    saved = _save_docked(start, monkeypatch, "centre")
    start().paint()

    desk = start()
    imgui.load_ini_settings_from_memory(saved)
    desk.show("host", _TABLE)
    desk.show("guest", _TEXT)

    assert desk.place("host") != desk.place("guest")


@_ONE_INCH
@pytest.mark.parametrize("moves_first", [True, False])
@pytest.mark.parametrize("minimized", ["host", "guest"])
def test_a_frame_saved_docked_and_minimized_is_restored_apart(
    start: Callable[[], _Desk],
    monkeypatch: pytest.MonkeyPatch,
    minimized: str,
    *,
    moves_first: bool,
) -> None:
    saved = _save_docked(
        start, monkeypatch, "centre", minimized, moves_first=moves_first
    )

    desk = start()
    imgui.load_ini_settings_from_memory(saved)
    for frame, content in (("host", _TABLE), ("guest", _TEXT)):
        desk.display.show_wire(frame, content, title="Report")
    desk.paint()
    desk.bring_back(minimized, "docked")

    assert desk.place("host") != desk.place("guest")


@_ONE_INCH
@pytest.mark.parametrize("first", ["host", "guest"])
def test_frames_docked_where_they_first_opened_open_apart(
    start: Callable[[], _Desk], monkeypatch: pytest.MonkeyPatch, first: str
) -> None:
    saved = _save_docked(start, monkeypatch, "centre", moves_first=False)

    desk = start()
    imgui.load_ini_settings_from_memory(saved)
    second = "guest" if first == "host" else "host"
    desk.show(first, _TABLE if first == "host" else _TEXT)
    desk.show(second, _TABLE if second == "host" else _TEXT)

    assert desk.place("host") != desk.place("guest")


def test_docking_is_off_in_the_running_app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Run the app's own runner without a window: it sets ImGui up in its own order."""
    monkeypatch.chdir(tmp_path)
    keeper = "punt_lux.display.setup.WindowGeometryKeeper"
    monkeypatch.setattr(keeper, MagicMock())  # it asks the window system
    monkeypatch.setattr(
        "punt_lux.display.setup.set_regular_activation_policy", lambda: None
    )
    hello_imgui = import_module("imgui_bundle.hello_imgui")
    params = DisplaySetup.parameters()
    params.platform_backend_type = hello_imgui.PlatformBackendType.null
    params.renderer_backend_type = hello_imgui.RendererBackendType.null
    seen: list[int] = []

    def post_init() -> None:
        # The null renderer draws nothing, so it needs no font texture.
        imgui.get_io().backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
        DisplaySetup.post_init()

    def show_gui() -> None:
        flags = imgui.get_io().config_flags
        seen.append(flags & imgui.ConfigFlags_.docking_enable.value)
        params.app_shall_exit = len(seen) == 3

    params.callbacks.post_init = post_init
    params.callbacks.show_gui = show_gui

    hello_imgui.run(params)

    assert seen == [0, 0, 0]


@_ONE_INCH
def test_a_frame_dropped_on_the_bottom_bar_keeps_its_title_bar_in_sight(
    desk: _Desk,
) -> None:
    desk.show("guest", _TEXT)
    bar = imgui.get_main_viewport().size.y - DockBar.height()
    size = desk.size("guest")

    desk.drag_title("guest", (400.0, bar + DockBar.height() / 2 - _GRIP[1]))
    desk.paint()

    assert not desk.display._server._scenes.docked_frames()
    assert desk.size("guest") == size
    title = desk.display.frame_window("guest").title_bar_height
    assert desk.place("guest")[1] + title <= bar


@_ONE_INCH
def test_dragging_a_button_out_of_the_bottom_bar_only_restores_its_frame(
    desk: _Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    desk.show("host", _TABLE)
    desk.show("guest", _TEXT)
    host = desk.drag_title("host", (480.0, 500.0))
    guest = desk.place("guest"), desk.size("guest")
    lefts: list[float] = []
    placed = DockPill.at

    def record(*args: Any) -> DockPill:
        lefts.append(args[3].x)
        return placed(*args)

    monkeypatch.setattr(DockPill, "at", record)
    desk.put_away("guest", "docked")
    assert [f.frame_id for f in desk.display._server._scenes.docked_frames()]
    io = imgui.get_io()

    bar = imgui.get_main_viewport().size.y - DockBar.height() / 2
    io.add_mouse_pos_event(lefts[-1] + 10.0, bar)
    desk.paint(3)
    io.add_mouse_button_event(0, True)
    desk.paint(3)
    io.add_mouse_pos_event(host[0] + 80.0, host[1] + _GRIP[1])
    desk.paint(3)
    io.add_mouse_button_event(0, False)
    desk.paint()

    assert not desk.display._server._scenes.docked_frames()
    assert (desk.place("guest"), desk.size("guest")) == guest
    assert desk.place("host") == host
