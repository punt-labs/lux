"""A tile's name keeps the tails of its letters and stays clear of the content."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

import pytest
from imgui_bundle import ImVec2, imgui

from punt_lux.display.fonts import FontLoader
from punt_lux.display.interface_face import InterfaceFace
from punt_lux.display.loaded_face import LoadedFace
from punt_lux.display.theme.lux_theme import LuxTheme
from punt_lux.display.theme.scale import Scale
from punt_lux.display.theme.tile_name import TileName

if TYPE_CHECKING:
    from collections.abc import Iterator

# What TileBorder pads above the content, plus the gap it adds under the name.
_CONTENT_TOP = 10.0
_TAILS = "gypjq"


@final
class _Draw:
    """Keep the clip's bottom and, per text, where its lowest ink lands."""

    clip_bottom: float
    ink_bottoms: list[float]

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.clip_bottom, self.ink_bottoms = 0.0, []
        return self

    def push_clip_rect(self, _low: ImVec2, high: ImVec2, _intersect: bool) -> None:
        self.clip_bottom = int(high.y)

    def pop_clip_rect(self) -> None:
        pass

    def add_rect_filled(self, *_args: object) -> None:
        pass

    def add_text(self, at: ImVec2, _colour: int, text: str) -> None:
        baked = imgui.get_font_baked()
        reach = max(baked.find_glyph(ord(c)).y1 for c in text if c in _TAILS)
        self.ink_bottoms.append(int(at.y) + reach)


@final
class _Spy:
    """Real ImGui, painting into a list that records."""

    draw: _Draw

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.draw = _Draw()
        return self

    def __getattr__(self, name: str) -> object:
        return getattr(imgui, name)

    def get_window_draw_list(self) -> _Draw:
        return self.draw


@pytest.fixture
def fonts(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    created = imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename("")
    io.display_size = ImVec2(800, 600)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    faces = []
    files = InterfaceFace.nearest("inter").files
    for path in (files.regular.path, files.bold.path):
        config = imgui.ImFontConfig()
        config.font_loader_flags = 1 << 2  # the hinting FontLoader asks for
        faces.append(io.fonts.add_font_from_file_ttf(str(path), 14.0, config))
    io.font_default = faces[0]
    monkeypatch.setattr(FontLoader, "size", 14.0)
    monkeypatch.setattr(FontLoader, "face", LoadedFace(*faces, *faces))
    yield
    imgui.destroy_context(created)


@pytest.mark.parametrize("is_selected", [True, False])
def test_the_tails_are_inside_the_clip_and_above_the_content(
    fonts: None, is_selected: bool
) -> None:
    spy = _Spy()
    imgui.get_io().delta_time = 1 / 60
    imgui.new_frame()
    imgui.set_next_window_size(ImVec2(400, 200))
    imgui.begin("tile")
    top = imgui.get_window_pos().y
    TileName(spy, LuxTheme.dark(), is_selected=is_selected).paint("jiggly_python")
    imgui.end()
    imgui.render()

    lowest = max(spy.draw.ink_bottoms)
    assert lowest <= spy.draw.clip_bottom
    assert lowest < top + Scale.px(_CONTENT_TOP)
