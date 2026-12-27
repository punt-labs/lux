"""The icons of Nerd Fonts, drawn from the face bundled with Lux."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest
from imgui_bundle import imgui

from punt_lux.display.fonts import FontLoader
from punt_lux.display.terminal import font
from punt_lux.display.terminal.fallback_fonts import FallbackFace, FallbackFonts
from punt_lux.display.terminal.terminal_face import TerminalFace

_ICONS = {
    "git branch": 0xF418,
    "folder": 0xF07C,
    "rounded separator": 0xE0B4,
    "file, in plane 15": 0xF0219,
}
_LEFT_OUT = {
    "Pomicons": range(0xE000, 0xE00B),
    "Weather Icons": range(0xE300, 0xE3E4),
    "ordinary symbols": (0x23FB, 0x2630, 0x2665, 0x26A1, 0x276C, 0x2B58),
}


@pytest.fixture
def atlas() -> Iterator[imgui.ImFontAtlas]:
    """Return a real atlas holding only the font of the interface."""
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(800.0, 600.0)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    io.fonts.add_font_default()
    yield io.fonts
    imgui.destroy_context()


def _load(monkeypatch: pytest.MonkeyPatch) -> imgui.ImFont:
    """Load the terminal font again and return its regular face."""
    monkeypatch.setattr(font.TerminalFont, "font", None)
    monkeypatch.setattr(font.TerminalFont, "_styles", {})
    font.TerminalFont.clear()
    font.TerminalFont.wear(TerminalFace.named("jetbrains_mono"))
    assert font.TerminalFont.font is not None
    return font.TerminalFont.font


def _shape(face: imgui.ImFont, codepoint: int) -> tuple[float, ...]:
    """Return a glyph's advance, left edge, width and height."""
    glyph = face.get_font_baked(font.TerminalFont.size).find_glyph(codepoint)
    return (glyph.advance_x, glyph.x0, glyph.x1 - glyph.x0, glyph.y1 - glyph.y0)


@pytest.mark.parametrize("codepoint", _ICONS.values(), ids=_ICONS.keys())
@pytest.mark.usefixtures("atlas")
def test_an_icon_comes_from_the_bundled_face(
    codepoint: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    every_face = _load(monkeypatch)
    only_icons = (FallbackFace(str(FallbackFonts.ICONS)),)
    monkeypatch.setattr(FallbackFonts, "FACES", only_icons)
    bundled = _load(monkeypatch)
    imgui.new_frame()

    drawn, expected = _shape(every_face, codepoint), _shape(bundled, codepoint)
    imgui.end_frame()

    assert bundled.is_glyph_in_font(codepoint)  # not the box for a missing glyph
    assert drawn == expected


@pytest.mark.parametrize("codepoint", _ICONS.values(), ids=_ICONS.keys())
@pytest.mark.parametrize("bold", [False, True], ids=["", "bold"])
@pytest.mark.parametrize("italic", [False, True], ids=["", "italic"])
@pytest.mark.usefixtures("atlas")
def test_every_face_of_the_terminal_has_the_icons(
    codepoint: int, bold: bool, italic: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    _load(monkeypatch)
    imgui.new_frame()
    with font.TerminalFont.worn(), font.TerminalFont.styled(bold=bold, italic=italic):
        has_icon = imgui.get_font().is_glyph_in_font(codepoint)
    imgui.end_frame()

    assert has_icon


def test_a_missing_icon_file_is_named_once_and_the_others_still_load(
    atlas: imgui.ImFontAtlas,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    icons = replace(FallbackFonts.FACES[0], path=str(tmp_path / "icons.ttf"))
    # a system face that is absent is expected, so nothing is said about it
    absent = FallbackFace(str(tmp_path / "system.ttf"))
    installed = FallbackFace(str(FontLoader.SYMBOLS))
    monkeypatch.setattr(FallbackFonts, "FACES", (icons, absent, installed))

    _load(monkeypatch)

    warnings = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    assert len(warnings) == 1
    assert icons.path in warnings[0]
    # each of the four faces has its own file and the installed fallback
    assert [len(face.sources) for face in list(atlas.fonts)[1:]] == [2] * 4


@pytest.mark.parametrize("codepoints", _LEFT_OUT.values(), ids=_LEFT_OUT.keys())
def test_the_bundled_face_leaves_out(
    codepoints: range | tuple[int, ...], atlas: imgui.ImFontAtlas
) -> None:
    face = atlas.add_font_from_file_ttf(str(FallbackFonts.ICONS), 13.0)

    assert face.is_glyph_in_font(_ICONS["git branch"])
    assert [hex(c) for c in codepoints if face.is_glyph_in_font(c)] == []


@pytest.mark.parametrize(
    "credit",
    [
        "Powerline Symbols",
        "Powerline Extra",
        "Font Awesome Extension",
        "Seti-UI",
        "Devicons",
        "Codicons",
        "Font Awesome Free",
        "Font Logos",
        "Octicons",
        "Material Design Icons",
        "Hack",
        "https://creativecommons.org/licenses/by/4.0/",
    ],
)
def test_the_notice_beside_the_face_credits(credit: str) -> None:
    notice = (FallbackFonts.ICONS.parent / "NOTICE.txt").read_text(encoding="utf-8")

    assert credit in notice


@pytest.mark.parametrize(
    ("name", "title"),
    [("LICENSE", "The MIT License"), ("Apache-2.0.txt", "Apache License")],
)
def test_the_licences_the_notice_refers_to_ship_with_it(name: str, title: str) -> None:
    folder = FallbackFonts.ICONS.parent

    assert name in (folder / "NOTICE.txt").read_text(encoding="utf-8")
    assert title in (folder / name).read_text(encoding="utf-8")
