"""Exercise extracted window defaults without starting a window or GL context."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

from punt_lux.display.fonts import FontLoader
from punt_lux.display.markdown_links import MarkdownLinks
from punt_lux.display.monitor_work_area import MonitorWorkArea
from punt_lux.display.setup import DisplaySetup


def test_runner_defaults_and_font_callback(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(
        MonitorWorkArea, "primary", classmethod(lambda _c: MonitorWorkArea(1440, 840))
    )
    monkeypatch.setattr(MonitorWorkArea, "all_monitors", classmethod(lambda _c: ()))
    params = DisplaySetup.parameters()
    assert params.app_window_params.window_title == "Lux"
    assert params.imgui_window_params.show_menu_bar
    assert not params.imgui_window_params.show_status_bar
    assert params.fps_idling.fps_idle == 30.0
    assert isinstance(params.callbacks.load_additional_fonts.__self__, FontLoader)


def test_addons_include_plots_and_markdown() -> None:
    addons = DisplaySetup.routing(MarkdownLinks.detached()).addons()
    assert addons.with_implot
    assert addons.with_markdown_options is not None or addons.with_markdown


def test_background_installs_dockspace_before_drawing_idle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []

    class FakeFlag:
        value = 7

    class FakeDockFlags:
        passthru_central_node = FakeFlag()

    class FakeColor:
        w = 0.94

    class FakeStyle:
        @staticmethod
        def color_(_index: object) -> FakeColor:
            return FakeColor()

    class FakeCol:
        window_bg = title_bg = title_bg_active = title_bg_collapsed = 0
        menu_bar_bg = popup_bg = 0

    class FakeImgui:
        DockNodeFlags_ = FakeDockFlags
        Col_ = FakeCol

        @staticmethod
        def get_style() -> FakeStyle:
            return FakeStyle()

        @staticmethod
        def dock_space_over_viewport(*, flags: int) -> None:
            assert flags == 7
            events.append("dock")

    def render_idle(_imgui: object) -> None:
        events.append("idle")

    monkeypatch.setattr("punt_lux.display.setup.render_idle", render_idle)
    DisplaySetup.background(FakeImgui)
    assert events == ["dock", "idle"]
