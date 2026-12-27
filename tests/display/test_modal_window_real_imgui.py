"""A dialog and a modal wear a selected float's frame, and show their whole title."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from imgui_bundle import imgui

from punt_lux.display.fonts import FontLoader
from punt_lux.display.interface_face import InterfaceFace
from punt_lux.display.loaded_face import LoadedFace
from punt_lux.display.theme.scale import Scale
from punt_lux.display.theme.worn_palette import WornPalette
from tests.display.real_imgui_popups import RealImguiPopups

if TYPE_CHECKING:
    from collections.abc import Iterator

_TITLE = "Publish 0.39.0?"


class _Dpi:
    """A style that reports one desktop scale and no font setting."""

    def __init__(self, dpi: float) -> None:
        self.font_scale_dpi = dpi


@pytest.fixture(params=[1.0, 1.25])
def dpi(request: pytest.FixtureRequest) -> float:
    return float(request.param)


@pytest.fixture
def display(monkeypatch: pytest.MonkeyPatch, dpi: float) -> Iterator[RealImguiPopups]:
    popups = RealImguiPopups(monkeypatch)
    fonts = imgui.get_io().fonts
    files, size = InterfaceFace.nearest("inter").files, FontLoader.default_size
    regular = fonts.add_font_from_file_ttf(str(files.regular.path), size)
    bold = fonts.add_font_from_file_ttf(str(files.bold.path), size)
    face = LoadedFace(regular, bold, regular, bold)
    monkeypatch.setattr(FontLoader, "face", face)
    style = imgui.get_style()
    style.font_scale_dpi = dpi
    # Glyphs alone are then textured, so a title's ink can be told from its ✕.
    style.anti_aliased_lines = False
    Scale.follow(_Dpi(dpi))
    popups.wear("dark")
    yield popups
    popups.destroy()
    Scale.follow(_Dpi(1.0))


def _window(display: RealImguiPopups, kind: str, title: str) -> imgui.internal.Window:
    name = f"ask{len(title)}"
    if kind == "dialog":
        display.show_dialog(name, frame=name, title=title)
    else:
        display.show_modal(name, frame=name, title=title)
    display.frames(5)
    return display._window(name)


def _title_ink(window: imgui.internal.Window) -> float:
    """Return how far right the title's glyphs reach, from the window's left."""
    white = imgui.get_font_tex_uv_white_pixel()
    text = imgui.get_color_u32(imgui.Col_.text.value)
    data = window.draw_list.vtx_buffer
    below = window.pos.y + window.title_bar_height
    return max(
        data[n].pos.x - window.pos.x
        for n in range(data.size())
        if data[n].pos.y < below and data[n].col == text and data[n].uv.x != white.x
    )


def test_a_dialog_shows_its_whole_title(display: RealImguiPopups) -> None:
    narrow = _title_ink(_window(display, "dialog", _TITLE))
    display.press_escape()
    # Trailing spaces paint nothing and leave the same title room to spare.
    roomy = _title_ink(_window(display, "dialog", _TITLE + " " * 6))

    assert narrow == pytest.approx(roomy)


def test_a_modal_with_a_long_title_shows_it_whole(display: RealImguiPopups) -> None:
    title = "Publish punt-lux 0.39.0 and its two libraries to the package index?"
    narrow = _title_ink(_window(display, "modal", title))
    display.press_escape()
    roomy = _title_ink(_window(display, "modal", title + " " * 6))

    assert narrow == pytest.approx(roomy)


@pytest.mark.parametrize("kind", ["dialog", "modal"])
def test_it_is_framed_as_a_selected_float(display: RealImguiPopups, kind: str) -> None:
    window = _window(display, kind, _TITLE)

    assert window.title_bar_height == pytest.approx(Scale.px(24.0), abs=1.0)
    assert window.window_padding.x == pytest.approx(Scale.pair(13.0, 13.0)[0], abs=1.0)
    ink = imgui.get_color_u32(WornPalette.current().ink.as_tuple())
    data = window.draw_list.vtx_buffer
    assert any(data[n].col == ink for n in range(data.size()))
