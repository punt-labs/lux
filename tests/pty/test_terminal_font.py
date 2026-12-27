"""The terminal's face, its size, and the fallback fonts merged into it."""

from __future__ import annotations

import struct
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

import pytest
from imgui_bundle import imgui

from punt_lux.display.point_size import PointSize
from punt_lux.display.terminal import font
from punt_lux.display.terminal.fallback_fonts import FallbackFonts
from punt_lux.display.terminal.painter import CellGrid

_MENLO = "/System/Library/Fonts/Menlo.ttc"
_ARIAL = "/System/Library/Fonts/Supplemental/Arial Unicode.ttf"
_HIRAGINO = "/System/Library/Fonts/Hiragino Sans GB.ttc"


def test_menlo_precedes_proportional_arial_for_mono_ornaments() -> None:
    """Its fixed-width glyphs must win over the proportional ones of Arial."""
    paths = [face.path for face in FallbackFonts.FACES]
    assert _MENLO in paths
    assert paths.index(_MENLO) < paths.index(_ARIAL)


def test_menlo_precedes_the_cjk_face_for_cyrillic_and_greek() -> None:
    """Hiragino draws these a full em wide, which one cell shrinks to half size."""
    paths = [face.path for face in FallbackFonts.FACES]
    assert paths.index(_MENLO) < paths.index(_HIRAGINO)


@pytest.mark.parametrize("fallbacks", [False, True])
def test_terminal_font_merges_only_existing_linux_fallbacks(fallbacks: bool) -> None:
    faces = [str(path) for path in font.TerminalFont.FILES.values()]
    available = set(faces)
    linux = {face.path for face in FallbackFonts.FACES if face.path.startswith("/usr/")}
    assert linux
    if fallbacks:
        available.update(linux)
    atlas = MagicMock()

    def exists(path: Path) -> bool:
        return str(path) in available

    with (
        patch(
            "punt_lux.display.terminal.font.Path.exists",
            exists,
        ),
        patch(
            "punt_lux.display.terminal.font.imgui.get_io",
            return_value=Mock(fonts=atlas),
        ),
        patch("imgui_bundle.imgui.ImFontConfig", side_effect=Mock),
        patch.object(font.TerminalFont, "font"),
        patch.object(font.TerminalFont, "_styled", {}),
    ):
        font.TerminalFont.load()
    paths = [call.args[0] for call in atlas.add_font_from_file_ttf.call_args_list]
    assert [path for path in paths if path in faces] == faces
    # each fallback file is read once, and its bytes shared by the other faces
    others = [path for path in paths if path not in faces]
    assert sorted(others) == sorted(linux if fallbacks else set())
    assert atlas.add_font.call_count == 3 * len(others)
    for call in atlas.add_font_from_file_ttf.call_args_list:
        if call.args[0] in faces:
            continue
        config = call.args[2]
        assert config.merge_mode
        if "Emoji" in call.args[0]:
            assert config.font_loader_flags == 1 << 8  # FreeType's LoadColor


def test_missing_primary_font_leaves_ui_font_in_place() -> None:
    with (
        patch("punt_lux.display.terminal.font.Path.exists", return_value=False),
        patch("punt_lux.display.terminal.font.imgui.get_io") as get_io,
    ):
        font.TerminalFont.load()
    get_io.assert_not_called()


# Claude Code's tree corner and mode arrows, and a joined-squares mark.
_SYMBOLS = (0x23BF, 0x23F5, 0x23FA, 0x29C9)
_SYSTEM_SYMBOLS = (
    Path("/System/Library/Fonts/Apple Symbols.ttf"),
    Path("/System/Library/Fonts/Supplemental/STIXTwoMath.otf"),
)


@pytest.mark.skipif(
    not all(path.is_file() for path in _SYSTEM_SYMBOLS),
    reason="macOS symbol fonts are not installed",
)
@pytest.mark.parametrize("codepoint", _SYMBOLS, ids=hex)
@pytest.mark.usefixtures("loaded")
def test_the_terminal_font_has_a_glyph_for_each_symbol(codepoint: int) -> None:
    regular = font.TerminalFont.font
    assert regular is not None
    assert regular.is_glyph_in_font(codepoint)


@pytest.fixture
def loaded(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Load the terminal font into a real ImGui atlas, in an open frame."""
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(800.0, 600.0)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    io.fonts.add_font_default()
    monkeypatch.setattr(font.TerminalFont, "font", None)
    monkeypatch.setattr(font.TerminalFont, "_styled", {})
    font.TerminalFont.load()
    imgui.new_frame()
    yield
    imgui.end_frame()
    imgui.destroy_context()


def _line_height(path: Path) -> float:
    """Return ascent plus descent of the font file at ``path``, per em."""
    data = path.read_bytes()
    count = struct.unpack(">H", data[4:6])[0]
    records = [data[12 + 16 * i : 28 + 16 * i] for i in range(count)]
    tables = {r[:4]: struct.unpack(">I", r[8:12])[0] for r in records}
    head, hhea = tables[b"head"], tables[b"hhea"]
    per_em = struct.unpack(">H", data[head + 18 : head + 20])[0]
    ascent, descent = struct.unpack(">hh", data[hhea + 4 : hhea + 8])
    return float((ascent - descent) / per_em)


@pytest.mark.parametrize("path", font.TerminalFont.FILES.values(), ids=lambda p: p.stem)
def test_each_packaged_face_has_the_line_height_its_size_is_worked_out_from(
    path: Path,
) -> None:
    assert _line_height(path) == pytest.approx(font.TerminalFont.LINE_HEIGHT)


def test_the_packaged_face_carries_its_licence() -> None:
    regular = font.TerminalFont.FILES[False, False]
    licence = (regular.parent / "OFL.txt").read_text(encoding="utf-8")
    assert "SIL OPEN FONT LICENSE Version 1.1" in licence


@pytest.mark.usefixtures("loaded")
def test_a_cell_is_the_size_ghostty_draws_at_the_same_points() -> None:
    em = PointSize.TERMINAL.pixels
    with font.TerminalFont.worn():
        cell = CellGrid.for_current_font(imgui.ImVec2(0.0, 0.0))

    # JetBrains Mono: 0.6 em across and 1.32 em down, in whole pixels
    assert (cell.cell_w, cell.cell_h) == (round(0.6 * em), round(1.32 * em))


@pytest.mark.parametrize("zoom", [0.5, 0.8, 1.5, 3.0])
@pytest.mark.usefixtures("loaded")
def test_the_terminal_does_not_follow_the_interface_zoom(zoom: float) -> None:
    with font.TerminalFont.worn():
        plain = imgui.get_font_size()
    imgui.get_style().font_scale_main = zoom

    with font.TerminalFont.worn():
        zoomed = imgui.get_font_size()

    assert zoomed == plain


@pytest.mark.parametrize("scale", [1.25, 2.0])
@pytest.mark.usefixtures("loaded")
def test_the_terminal_follows_the_desktop_scale(scale: float) -> None:
    imgui.get_style().font_scale_dpi = scale

    with font.TerminalFont.worn():
        size = imgui.get_font_size()

    assert size == round(font.TerminalFont.size * scale)


@pytest.mark.skipif(
    not Path(_HIRAGINO).is_file(), reason="macOS CJK fonts are not installed"
)
@pytest.mark.parametrize("glyph", ["\u6f22", "\u304b", "\uae00"], ids=ascii)
@pytest.mark.usefixtures("loaded")
def test_a_wide_character_fits_its_two_cells(glyph: str) -> None:
    with font.TerminalFont.worn():
        cell = CellGrid.for_current_font(imgui.ImVec2(0.0, 0.0))
        baked = imgui.get_font().get_font_baked(imgui.get_font_size())
        face = baked.find_glyph(ord(glyph))

    assert face.x1 <= 2 * cell.cell_w
    assert face.x1 - face.x0 > cell.cell_w  # and is not a shrunken stand-in


_STYLES = [(False, False), (True, False), (False, True), (True, True)]


@contextmanager
def _styled(*, bold: bool = False, italic: bool = False) -> Generator[None]:
    """Draw what follows as the terminal draws such text."""
    with font.TerminalFont.worn(), font.TerminalFont.styled(bold=bold, italic=italic):
        yield


@pytest.mark.usefixtures("loaded")
def test_bold_and_italic_text_have_faces_of_their_own() -> None:
    names = []
    for bold, italic in _STYLES:
        with _styled(bold=bold, italic=italic):
            names.append(imgui.get_font().get_debug_name())

    assert names == [
        "JetBrainsMono-Regular.ttf",
        "JetBrainsMono-Bold.ttf",
        "JetBrainsMono-Italic.ttf",
        "JetBrainsMono-BoldItalic.ttf",
    ]


@pytest.mark.parametrize("scale", [1.0, 1.25, 1.5, 2.0])
@pytest.mark.usefixtures("loaded")
def test_every_face_has_the_same_cell(scale: float) -> None:
    imgui.get_style().font_scale_dpi = scale
    cells = set()
    for bold, italic in _STYLES:
        with _styled(bold=bold, italic=italic):
            grid = CellGrid.for_current_font(imgui.ImVec2(0.0, 0.0))
            cells.add((grid.cell_w, grid.cell_h))

    assert len(cells) == 1


@pytest.mark.skipif(
    not all(path.is_file() for path in (Path(_HIRAGINO), *_SYSTEM_SYMBOLS)),
    reason="macOS fonts are not installed",
)
@pytest.mark.parametrize(
    "codepoint", [*_SYMBOLS, 0x6F22, 0xAE00, 0x3B1, 0x416], ids=hex
)
@pytest.mark.parametrize(("bold", "italic"), _STYLES[1:])
@pytest.mark.usefixtures("loaded")
def test_every_face_falls_back_for_what_it_lacks(
    codepoint: int, bold: bool, italic: bool
) -> None:
    with _styled(bold=bold, italic=italic):
        assert imgui.get_font().is_glyph_in_font(codepoint)


def test_a_missing_bold_face_leaves_bold_text_in_the_regular_one(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, request: pytest.FixtureRequest
) -> None:
    files = {**font.TerminalFont.FILES, (True, False): tmp_path / "absent.ttf"}
    monkeypatch.setattr(font.TerminalFont, "FILES", files)
    request.getfixturevalue("loaded")

    with _styled(bold=True):
        assert imgui.get_font().get_debug_name() == "JetBrainsMono-Regular.ttf"
