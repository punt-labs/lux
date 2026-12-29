"""Exercise extracted window defaults without starting a window or GL context."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

from imgui_bundle import hello_imgui

from punt_lux.display import setup
from punt_lux.display.markdown_host import MarkdownHost
from punt_lux.display.monitor_work_area import MonitorWorkArea
from punt_lux.display.setup import DisplaySetup


def test_runner_defaults(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(
        MonitorWorkArea, "primary", classmethod(lambda _c: MonitorWorkArea(1440, 840))
    )
    monkeypatch.setattr(MonitorWorkArea, "all_monitors", classmethod(lambda _c: ()))
    params = DisplaySetup.parameters()
    assert params.app_window_params.window_title == "Lux"
    assert not params.imgui_window_params.show_menu_bar  # the surfaces draw it
    assert not params.imgui_window_params.show_status_bar
    assert params.fps_idling.fps_idle == 30.0


def test_addons_include_plots_and_markdown() -> None:
    addons = DisplaySetup.routing(MarkdownHost.detached()).addons()
    assert addons.with_implot
    assert addons.with_markdown_options is not None or addons.with_markdown


def test_background_fills_the_desktop_then_draws_idle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []

    class FakeDrawList:
        @staticmethod
        def add_rect_filled(*_args: object) -> None:
            events.append("desktop")

    def color_(_index: int) -> tuple[float, float, float, float]:
        return (0.0, 0.0, 0.0, 1.0)

    class FakeImgui:
        Col_ = SimpleNamespace(docking_empty_bg=0)

        @staticmethod
        def get_main_viewport() -> object:
            return SimpleNamespace(
                pos=SimpleNamespace(x=0.0, y=0.0),
                size=SimpleNamespace(x=800.0, y=600.0),
            )

        @staticmethod
        def get_style() -> object:
            return SimpleNamespace(color_=color_)

        @staticmethod
        def get_color_u32(_colour: object) -> int:
            return 0

        @staticmethod
        def get_window_draw_list() -> FakeDrawList:
            return FakeDrawList()

    def render_idle(_imgui: object) -> None:
        events.append("idle")

    monkeypatch.setattr("punt_lux.display.setup.render_idle", render_idle)
    DisplaySetup.background(FakeImgui)
    assert events == ["desktop", "idle"]


def test_post_init_watches_the_windows_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    watched: list[int] = []

    class FakeWindow:
        def __init__(self, address: int) -> None:
            self._address = address

        def observe_keys(self, _observe: object) -> object:
            watched.append(self._address)
            return object()

    def address() -> int:
        return 7

    def activate() -> None:
        pass

    monkeypatch.setattr(hello_imgui, "get_glfw_window_address", address, raising=False)
    monkeypatch.setattr(setup, "set_regular_activation_policy", activate)
    monkeypatch.setattr(setup, "GlfwWindow", FakeWindow)

    DisplaySetup.post_init()

    assert watched == [7]
