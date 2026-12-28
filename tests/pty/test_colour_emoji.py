"""Emoji in a terminal: drawn in colour, from the face bundled with Lux."""

from __future__ import annotations

from collections.abc import Iterator

import numpy as np
import pytest
from imgui_bundle import imgui

from punt_lux.display.terminal.fallback_fonts import FallbackFonts
from punt_lux.display.terminal.font import TerminalFont
from punt_lux.display.terminal.model import Run
from punt_lux.display.terminal.painter import CellGrid
from punt_lux.display.terminal.run_pieces import RunPieces
from punt_lux.display.terminal.terminal_face import TerminalFace

_EMOJI = "\u2705\u274c\u2b50\U0001f680\U0001f600\U0001f44d\U0001f4e6\U0001f512"
_TEXT = "\u2764\u26a0\u2714\u23fa\u2600"  # emoji only when a program asks


@pytest.fixture(autouse=True)
def _frame(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Open a frame of a real ImGui, with the terminal's faces loaded."""
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(800.0, 600.0)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    io.fonts.add_font_default()
    monkeypatch.setattr(TerminalFont, "font", None)
    monkeypatch.setattr(TerminalFont, "_styles", {})
    TerminalFont.clear()
    TerminalFont.wear(TerminalFace.named("jetbrains_mono"))
    imgui.new_frame()
    yield
    imgui.end_frame()
    imgui.destroy_context()


def _glyph(character: str) -> imgui.ImFontGlyph:
    baked = imgui.get_font().get_font_baked(imgui.get_font_size())
    return baked.find_glyph(ord(character))


@pytest.mark.parametrize("bold", [False, True], ids=["", "bold"])
@pytest.mark.parametrize("italic", [False, True], ids=["", "italic"])
@pytest.mark.parametrize("emoji", _EMOJI, ids=ascii)
def test_an_emoji_has_colour_and_fits_its_two_cells(
    emoji: str, bold: bool, italic: bool
) -> None:
    with TerminalFont.worn(), TerminalFont.styled(bold=bold, italic=italic):
        cell = CellGrid.for_current_font(imgui.ImVec2(0.0, 0.0))
        glyph = _glyph(emoji)

    assert glyph.is_colored()
    assert cell.cell_w < glyph.x1 <= 2 * cell.cell_w
    assert glyph.x0 >= 0
    assert glyph.y0 >= 0
    assert glyph.y1 <= cell.cell_h


@pytest.mark.parametrize("symbol", _TEXT, ids=ascii)
def test_a_symbol_that_is_text_by_default_keeps_the_colour_of_text(symbol: str) -> None:
    with TerminalFont.worn():
        assert not _glyph(symbol).is_colored()


@pytest.mark.parametrize(
    ("cluster", "drawn"),
    [
        ("\u2764\ufe0f", "\u2764"),
        ("\u26a0\ufe0f", "\u26a0"),
        ("1\ufe0f\u20e3", "1"),
        ("\U0001f44d\U0001f3fd", "\U0001f44d"),
        ("\U0001f469\U0001f3fd\u200d\U0001f4bb", "\U0001f469"),
        ("\U0001f3fd", "\U0001f3fd"),
        ("\U0001f1ec\U0001f1e7", "\U0001f1ec\U0001f1e7"),
        ("\U0001f3f4\U000e0067\U000e0062\U000e007f", "\U0001f3f4"),
        ("\u1112\u1161\u11ab", "\ud55c"),
    ],
    ids=[
        "heart",
        "warning",
        "key cap",
        "skin tone",
        "joined",
        "a tone by itself",
        "flag",
        "tagged flag",
        "Hangul",
    ],
)
def test_a_wide_cluster_draws_no_code_point_of_its_own_for_a_change(
    cluster: str, drawn: str
) -> None:
    run = Run(0, cluster, 2, (255, 255, 255), wide=True)

    assert [text for _, text, _ in RunPieces().of(run, 8.0)] == [drawn]


def test_a_narrow_symbol_asked_for_as_text_draws_nothing_after_it() -> None:
    run = Run(0, "\u2600\ufe0e", 1, (255, 255, 255))
    with TerminalFont.worn():
        pieces = list(RunPieces().of(run, 8.0))

    assert [text for _, text, _ in pieces] == ["\u2600"]


def test_no_emoji_is_too_dark_for_a_dark_terminal() -> None:
    candidates = (*range(0x2300, 0x2C00), *range(0x1F300, 0x1FB00))
    with TerminalFont.worn():
        colored = [c for c in map(chr, candidates) if _glyph(c).is_colored()]
        # ImGui moves its records as it bakes, so look each one up when all are.
        glyphs = {emoji: _glyph(emoji) for emoji in colored}
    atlas = imgui.get_io().fonts.tex_data
    texels = np.array(atlas.get_pixels_array(), dtype=np.uint8).reshape(
        atlas.height, atlas.width, -1
    )

    def brightest(glyph: imgui.ImFontGlyph) -> int:
        rows = slice(round(glyph.v0 * atlas.height), round(glyph.v1 * atlas.height))
        cols = slice(round(glyph.u0 * atlas.width), round(glyph.u1 * atlas.width))
        ink = texels[rows, cols]
        return int(ink[ink[..., 3] > 100][:, :3].max(initial=0))

    assert len(glyphs) > 1000
    assert [emoji for emoji, glyph in glyphs.items() if brightest(glyph) < 0x60] == []


def test_the_emoji_face_carries_its_licences() -> None:
    folder = FallbackFonts.EMOJI.parent
    notice = (folder / "NOTICE.txt").read_text(encoding="utf-8")
    art = (folder / "CC-BY-4.0.txt").read_text(encoding="utf-8")
    code = (folder / "Apache-2.0.txt").read_text(encoding="utf-8")

    assert "Copyright 2019 Twitter, Inc and other contributors" in notice
    assert "Lux changed the font" in notice
    assert "Attribution 4.0 International" in art
    assert "Version 2.0, January 2004" in code
