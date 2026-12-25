"""Frame windows are opaque in every theme, through real ImGui.

A translucent ``window_bg`` lets a frame show the one stacked behind it. The
check reads the style a theme leaves after the Display's own per-frame
background step, with no ImGui call stubbed.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from imgui_bundle import imgui

from punt_lux.display.live_context import LiveContext
from punt_lux.display.setup import DisplaySetup
from punt_lux.display.theme.lux_theme import LuxTheme
from punt_lux.display.theme.style_writer import ImGuiStyleWriter

_THEMES: dict[str, LuxTheme] = {theme.name: theme for theme in LuxTheme.offered()}


@pytest.fixture
def context() -> Iterator[None]:
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(1000.0, 800.0)
    io.config_flags |= imgui.ConfigFlags_.docking_enable.value
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    yield
    imgui.destroy_context()


_SURFACES = (
    "window_bg",
    "title_bg",
    "title_bg_active",
    "title_bg_collapsed",
    "menu_bar_bg",
    "popup_bg",
)


@pytest.mark.parametrize("surface", _SURFACES)
@pytest.mark.parametrize("theme", sorted(_THEMES))
def test_frame_surface_is_opaque(context: None, theme: str, surface: str) -> None:
    ImGuiStyleWriter(imgui).write(_THEMES[theme])
    imgui.new_frame()
    DisplaySetup.background(imgui)
    alpha = imgui.get_style().color_(getattr(imgui.Col_, surface)).w
    imgui.end_frame()
    assert alpha == 1.0


def test_no_background_frame_stays_transparent(context: None) -> None:
    ImGuiStyleWriter(imgui).write(LuxTheme.dark())
    imgui.new_frame()
    DisplaySetup.background(imgui)
    imgui.set_next_window_pos(imgui.ImVec2(50.0, 50.0))
    imgui.set_next_window_size(imgui.ImVec2(200.0, 100.0))
    imgui.begin("ghost", None, imgui.WindowFlags_.no_background.value)
    flags = LiveContext().current_window.flags
    imgui.end()
    imgui.end_frame()
    assert flags & imgui.WindowFlags_.no_background.value
