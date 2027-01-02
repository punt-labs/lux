"""The terminal's face, its size, and the fallback fonts merged into it."""

from __future__ import annotations

import logging
import os
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

import pytest
from imgui_bundle import imgui

from punt_lux.display.font_atlas import FontRejectedError
from punt_lux.display.fonts import FontLoader
from punt_lux.display.point_size import PointSize
from punt_lux.display.terminal import font
from punt_lux.display.terminal.fallback_fonts import FallbackFace, FallbackFonts
from punt_lux.display.terminal.painter import CellGrid
from punt_lux.display.terminal.terminal_face import TerminalFace
from punt_lux.display.typeface import FaceFiles, FontFile

_JETBRAINS = TerminalFace.named("jetbrains_mono").files
_FILES = (
    _JETBRAINS.regular,
    _JETBRAINS.bold,
    _JETBRAINS.italic,
    _JETBRAINS.bold_italic,
)
_REGULAR = _JETBRAINS.regular.path


def _load(files: FaceFiles = _JETBRAINS) -> None:
    """Draw terminals in ``files``, over an atlas with no terminal font yet."""
    font.TerminalFont.clear()
    font.TerminalFont.wear(TerminalFace("probe", "Probe", (files,)))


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


def _bundled_paths() -> set[str]:
    return {face.path for face in FallbackFonts.FACES if face.is_bundled}


@pytest.mark.parametrize("fallbacks", [False, True])
def test_terminal_font_merges_only_existing_linux_fallbacks(fallbacks: bool) -> None:
    faces = [str(file.path) for file in _FILES]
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
            "punt_lux.display.terminal.fallback_fonts.Path.exists",
            exists,
        ),
        patch(
            "punt_lux.display.terminal.font.imgui.get_io",
            return_value=Mock(fonts=atlas),
        ),
        patch("imgui_bundle.imgui.ImFontConfig", side_effect=Mock),
        patch.object(font.TerminalFont, "font"),
        patch.object(font.TerminalFont, "_styles", {}),
    ):
        _load()
    paths = [call.args[0] for call in atlas.add_font_from_file_ttf.call_args_list]
    assert [path for path in paths if path in faces] == faces
    # each fallback file is read once, and its bytes shared by the other faces
    others = [path for path in paths if path not in faces]
    # the bundled faces are always asked for, so that a missing file is reported
    system = linux if fallbacks else set[str]()
    assert sorted(others) == sorted({*_bundled_paths(), *system})
    assert atlas.add_font.call_count == 3 * len(others)
    for call in atlas.add_font_from_file_ttf.call_args_list:
        if call.args[0] in faces:
            continue
        config = call.args[2]
        assert config.merge_mode
        if "Emoji" in call.args[0]:
            assert config.font_loader_flags == 1 << 8  # FreeType's LoadColor


# Claude Code's tree corner and mode arrows, and a joined-squares mark.
_SYMBOLS = (0x23BF, 0x23F5, 0x23FA, 0x29C9)
_SYSTEM_SYMBOLS = (
    Path("/System/Library/Fonts/Apple Symbols.ttf"),
    Path("/System/Library/Fonts/Supplemental/STIXTwoMath.otf"),
)


@pytest.mark.parametrize("codepoint", _SYMBOLS, ids=hex)
@pytest.mark.usefixtures("no_system_faces", "loaded")
def test_the_symbols_need_no_font_from_the_system(codepoint: int) -> None:
    for bold, italic in _STYLES:
        with _styled(bold=bold, italic=italic):
            assert imgui.get_font().is_glyph_in_font(codepoint)


@pytest.fixture
def no_system_faces(monkeypatch: pytest.MonkeyPatch) -> None:
    """Leave only the faces Lux ships, as on a machine with few fonts."""
    bundled = tuple(face for face in FallbackFonts.FACES if face.is_bundled)
    monkeypatch.setattr(FallbackFonts, "FACES", bundled)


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
    monkeypatch.setattr(font.TerminalFont, "_styles", {})
    _load()
    imgui.new_frame()
    yield
    imgui.end_frame()
    imgui.destroy_context()


@pytest.mark.parametrize("folder", ["jetbrains_mono", "noto_symbols", "noto_math"])
def test_a_packaged_face_carries_its_licence(folder: str) -> None:
    fonts = _REGULAR.parents[1]
    licence = (fonts / folder / "OFL.txt").read_text(encoding="utf-8")
    assert "SIL OPEN FONT LICENSE Version 1.1" in licence


@pytest.mark.usefixtures("loaded")
def test_a_cell_is_the_size_ghostty_draws_at_the_same_points() -> None:
    em = PointSize.TERMINAL.pixels
    with font.TerminalFont.worn():
        cell = CellGrid.for_current_font(imgui.ImVec2(0.0, 0.0))

    # JetBrains Mono: 0.6 em across and 1.32 em down, in whole pixels
    assert (cell.cell_w, cell.cell_h) == (round(0.6 * em), round(1.32 * em))


@pytest.mark.parametrize("size", [7.0, 32.0])
@pytest.mark.usefixtures("loaded")
def test_the_terminal_does_not_follow_the_interface_size(size: float) -> None:
    with font.TerminalFont.worn():
        plain = imgui.get_font_size()
    imgui.get_style().font_size_base = size

    with font.TerminalFont.worn():
        after = imgui.get_font_size()

    assert after == plain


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
    styled = font.TerminalFont.styled(bold=bold, italic=italic)
    with font.TerminalFont.worn(), styled:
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


_BROKEN = ("corrupt", "truncated", "empty", "unreadable", "directory", "absent")
_ONLY_DEJAVU = 0x21BA  # JetBrains Mono lacks it


@pytest.fixture(params=_BROKEN)
def broken(request: pytest.FixtureRequest, tmp_path: Path) -> Path:
    """Return the path of a font file that cannot be loaded."""
    path = tmp_path / f"{request.param}.ttf"
    match request.param:
        case "corrupt":
            path.write_bytes(b"not a font" * 500)
        case "truncated":
            path.write_bytes(_REGULAR.read_bytes()[:4000])
        case "empty":
            path.touch()
        case "unreadable":
            path.write_bytes(_REGULAR.read_bytes())
            path.chmod(0)
            if os.access(path, os.R_OK):
                pytest.skip("this user can read every file")
        case "directory":
            path.mkdir()
        case _:
            assert request.param == "absent"
    return path


@pytest.fixture
def atlas(monkeypatch: pytest.MonkeyPatch) -> Iterator[imgui.ImFontAtlas]:
    """Return a real atlas holding only the font of the interface."""
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(800.0, 600.0)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    io.fonts.add_font_default()
    dejavu = FallbackFace(str(FontLoader.SYMBOLS))
    monkeypatch.setattr(FallbackFonts, "FACES", (dejavu,))
    monkeypatch.setattr(font.TerminalFont, "font", None)
    monkeypatch.setattr(font.TerminalFont, "_styles", {})
    yield io.fonts
    imgui.destroy_context()


def _warnings(caplog: pytest.LogCaptureFixture, path: Path) -> list[str]:
    """Return the warnings that name ``path``."""
    return [
        record.getMessage()
        for record in caplog.records
        if record.levelno == logging.WARNING and str(path) in record.getMessage()
    ]


def test_a_broken_fallback_is_skipped_and_the_others_still_load(
    broken: Path,
    atlas: imgui.ImFontAtlas,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    faces = (FallbackFace(str(broken)), *FallbackFonts.FACES)
    monkeypatch.setattr(FallbackFonts, "FACES", faces)

    _load()

    terminal = list(atlas.fonts)[1:]
    assert [len(face.sources) for face in terminal] == [2] * 4
    assert all(face.is_glyph_in_font(_ONLY_DEJAVU) for face in terminal)
    # one that is not installed is expected, so it is passed over in silence
    assert len(_warnings(caplog, broken)) == int(broken.exists())


def test_fallbacks_that_are_all_broken_are_each_named_once(
    broken: Path,
    atlas: imgui.ImFontAtlas,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr(FallbackFonts, "FACES", (FallbackFace(str(broken)),))

    _load()

    assert [len(face.sources) for face in atlas.fonts] == [1] * 5
    assert len(_warnings(caplog, broken)) == int(broken.exists())


@pytest.mark.parametrize("style", range(4))
def test_a_face_with_a_broken_file_is_refused_whole(
    broken: Path, atlas: imgui.ImFontAtlas, style: int
) -> None:
    if not broken.is_file():
        pytest.skip("a style that is not installed is drawn in its nearest one")
    files = list(_FILES)
    files[style] = FontFile(broken)

    with pytest.raises(FontRejectedError, match=broken.name):
        _load(FaceFiles(*files))

    assert font.TerminalFont.font is None
    assert [len(face.sources) for face in atlas.fonts] == [1]
