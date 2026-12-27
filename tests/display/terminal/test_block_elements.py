"""Block characters paint exactly the parts of the cell they name."""

from __future__ import annotations

import dataclasses
from collections import Counter
from collections.abc import Callable, Iterator
from unittest.mock import Mock

import pytest
from imgui_bundle import imgui

from punt_lux.display.fonts import FontLoader
from punt_lux.display.terminal.cell_text import CellText
from punt_lux.display.terminal.fallback_fonts import FallbackFace, FallbackFonts
from punt_lux.display.terminal.font import TerminalFont
from punt_lux.display.terminal.glyph_fit import GlyphFit
from punt_lux.display.terminal.model import Run
from punt_lux.display.terminal.painter import CellGrid, Painter
from punt_lux.display.terminal.render_state import RenderState
from punt_lux.display.terminal.terminal_face import TerminalFace
from punt_lux.display.terminal.view import TerminalView
from punt_lux.display.theme.lux_theme import LuxTheme

# (left, top, right, bottom) of a cell, in eighths.
type Part = tuple[float, float, float, float]

_FULL: Part = (0, 0, 8, 8)
_UL: Part = (0, 0, 4, 4)
_UR: Part = (4, 0, 8, 4)
_LL: Part = (0, 4, 4, 8)
_LR: Part = (4, 4, 8, 8)

_PARTS: dict[str, tuple[Part, ...]] = {
    "\u2580": ((0, 0, 8, 4),),
    **{chr(0x2580 + n): ((0, 8 - n, 8, 8),) for n in range(1, 8)},
    "\u2588": (_FULL,),
    **{chr(0x2590 - n): ((0, 0, n, 8),) for n in range(1, 8)},
    "\u2590": ((4, 0, 8, 8),),
    "\u2591": (_FULL,),
    "\u2592": (_FULL,),
    "\u2593": (_FULL,),
    "\u2594": ((0, 0, 8, 1),),
    "\u2595": ((7, 0, 8, 8),),
    "\u2596": (_LL,),
    "\u2597": (_LR,),
    "\u2598": (_UL,),
    "\u2599": (_UL, _LL, _LR),
    "\u259a": (_UL, _LR),
    "\u259b": (_UL, _UR, _LL),
    "\u259c": (_UL, _UR, _LR),
    "\u259d": (_UR,),
    "\u259e": (_UR, _LL),
    "\u259f": (_UR, _LL, _LR),
}
_DENSITY = {"\u2591": 0.25, "\u2592": 0.5, "\u2593": 0.75}
_INK = (255, 0, 0)
_SCALES = [1.0, 1.25, 1.5]


class Screen:
    """A terminal painted by real ImGui, read back from its vertices."""

    def __init__(
        self, text: str, theme: LuxTheme, origin: tuple[float, float] = (16.0, 32.0)
    ) -> None:
        view = TerminalView(colours=theme.terminal)
        view.feed(f"\x1b[?25l\x1b[38;2;255;0;0m{text}".encode())
        view.state.update()
        self._view, self._colours = view, theme.terminal
        self.paint(origin)

    def paint(
        self,
        origin: tuple[float, float],
        reshape: Callable[[CellGrid], CellGrid] | None = None,  # as measured
    ) -> None:
        """Paint the screen with the grid at ``origin``, keeping what is painted."""
        imgui.new_frame()
        imgui.set_next_window_pos(imgui.ImVec2(0, 0))
        imgui.set_next_window_size(imgui.ImVec2(800, 600))
        imgui.begin("terminal")
        imgui.push_font(TerminalFont.font, TerminalFont.size)
        self.grid = CellGrid.for_current_font(imgui.ImVec2(*origin))
        self.grid = reshape(self.grid) if reshape else self.grid
        Painter(self._colours).paint(self._view.state, self.grid, focused=True)
        vertices = imgui.get_window_draw_list().vtx_buffer
        drawn = [vertices[i] for i in range(len(vertices))]
        self.colours = [
            (v.col & 0xFF, (v.col >> 8) & 0xFF, (v.col >> 16) & 0xFF) for v in drawn
        ]
        self._ink = [
            (v.pos.x, v.pos.y, v.col >> 24)
            for v, colour in zip(drawn, self.colours, strict=True)
            if colour == _INK
        ]
        self.atlas_places = [
            (v.uv.x, v.uv.y)
            for v, colour in zip(drawn, self.colours, strict=True)
            if colour == _INK
        ]
        imgui.pop_font()
        imgui.end()
        imgui.end_frame()

    def painted(self) -> Counter[tuple[int, int]]:
        """How many times each pixel is painted in the text colour."""
        pixels: Counter[tuple[int, int]] = Counter()
        for first in range(0, len(self._ink), 4):
            xs, ys, _ = zip(*self._ink[first : first + 4], strict=True)
            pixels.update(self._pixels(min(xs), min(ys), max(xs), max(ys)))
        return pixels

    def feed(self, text: str) -> None:
        self._view.feed(text.encode())
        self._view.state.update()

    def wear(self, theme: LuxTheme) -> None:
        self._view.wear(theme.terminal)
        self._colours = theme.terminal
        self._view.state.update()

    def ink(self) -> list[tuple[float, float]]:
        """The vertices drawn in the text colour."""
        return [(x, y) for x, y, _ in self._ink]

    def opacities(self) -> set[int]:
        return {alpha for _, _, alpha in self._ink}

    def cell_part(self, col: int, row: int, part: Part) -> set[tuple[int, int]]:
        left, top, right, bottom = part
        x, y = self.grid.origin.x, self.grid.origin.y
        return set(
            self._pixels(
                x + (col + left / 8) * self.grid.cell_w,
                y + (row + top / 8) * self.grid.cell_h,
                x + (col + right / 8) * self.grid.cell_w,
                y + (row + bottom / 8) * self.grid.cell_h,
            )
        )

    @staticmethod
    def _pixels(
        left: float, top: float, right: float, bottom: float
    ) -> list[tuple[int, int]]:
        """The pixels a rectangle covers: those whose centre is inside it."""
        columns = range(int(left + 0.5), int(right + 0.5))
        rows = range(int(top + 0.5), int(bottom + 0.5))
        return [(x, y) for x in columns for y in rows]


@pytest.fixture(params=_SCALES, ids=lambda s: f"{s:.0%}")
def font(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(800.0, 600.0)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    imgui.get_style().font_scale_dpi = request.param
    io.fonts.add_font_default_bitmap()  # named, so the density cannot change it
    monkeypatch.setattr(TerminalFont, "font", None)
    monkeypatch.setattr(TerminalFont, "_styles", {})
    TerminalFont.clear()
    TerminalFont.wear(TerminalFace.named("jetbrains_mono"))
    yield
    imgui.destroy_context()


@pytest.mark.parametrize("glyph", _PARTS, ids=ascii)
@pytest.mark.usefixtures("font")
def test_a_block_character_paints_exactly_its_part_of_the_cell(glyph: str) -> None:
    screen = Screen(f"\r\n {glyph}", LuxTheme.dark())

    expected = set().union(*(screen.cell_part(1, 1, p) for p in _PARTS[glyph]))

    assert screen.painted() == Counter(expected)


@pytest.mark.parametrize(
    ("top", "bottom"),
    [("\u2588\u2588\u2588", "\u2588\u2588\u2588"), ("\u2584\u2584", "\u2580\u2580")],
    ids=["full over full", "lower half over upper half"],
)
@pytest.mark.usefixtures("font")
def test_stacked_rows_join_with_no_gap_and_no_overlap(top: str, bottom: str) -> None:
    screen = Screen(f"{top}\r\n{bottom}", LuxTheme.dark())

    expected: set[tuple[int, int]] = set()
    for row, text in enumerate((top, bottom)):
        for col, glyph in enumerate(text):
            expected |= screen.cell_part(col, row, _PARTS[glyph][0])

    assert screen.painted() == Counter(expected)


@pytest.mark.parametrize("theme", LuxTheme.offered(), ids=lambda t: t.name)
@pytest.mark.parametrize("glyph", _DENSITY, ids=ascii)
@pytest.mark.usefixtures("font")
def test_a_shade_fills_its_cell_at_the_density_it_names(
    theme: LuxTheme, glyph: str
) -> None:
    screen = Screen(glyph, theme)

    assert screen.painted() == Counter(screen.cell_part(0, 0, _FULL))
    (opacity,) = screen.opacities()
    assert opacity / 255 == pytest.approx(_DENSITY[glyph], abs=0.005)


@pytest.mark.usefixtures("font")
def test_text_beside_block_characters_is_still_drawn() -> None:
    mixed = Screen("ab\u2588cd", LuxTheme.dark())
    block = mixed.cell_part(2, 0, _FULL)

    letters = set(mixed.painted()) - block

    assert block <= set(mixed.painted())
    assert min(x for x, _ in letters) < min(x for x, _ in block)
    assert max(x for x, _ in letters) > max(x for x, _ in block)


@pytest.mark.usefixtures("font")
@pytest.mark.parametrize("theme", LuxTheme.offered(), ids=lambda t: t.name)
def test_the_selection_tint_is_painted_over_a_block(
    monkeypatch: pytest.MonkeyPatch, theme: LuxTheme
) -> None:
    monkeypatch.setattr(RenderState, "selection", property(lambda _: {0: (0, 1)}))

    colours = Screen("\u2588\u2588", theme).colours

    block = colours.index(_INK)
    assert theme.terminal.selection in colours[block:]


@pytest.mark.usefixtures("font")
def test_a_block_meets_a_coloured_background_on_the_same_pixel() -> None:
    screen = Screen(
        "\x1b[48;2;255;0;0m  \x1b[0m\x1b[38;2;255;0;0m\u2588\u2588",
        LuxTheme.dark(),
        origin=(16.3, 32.7),
    )

    expected = [screen.cell_part(col, 0, _FULL) for col in range(4)]

    assert screen.painted() == Counter(set().union(*expected))


@pytest.mark.usefixtures("font")
def test_edges_land_on_device_pixels_of_a_dense_display() -> None:
    imgui.get_io().display_framebuffer_scale = imgui.ImVec2(2.0, 2.0)
    screen = Screen("\u2584\u2590", LuxTheme.dark(), origin=(16.3, 32.7))
    ink, grid = screen.ink(), screen.grid
    quads = [ink[i : i + 4] for i in range(0, len(ink), 4)]

    painted = [[(2 * x, 2 * y) for x, y in quad] for quad in quads]

    x, y, w, h = grid.origin.x, grid.origin.y, grid.cell_w, grid.cell_h
    expected = [
        (x + left * w, y + top * h, x + right * w, y + h)
        for left, top, right in ((0.0, 0.5, 1.0), (1.5, 0.0, 2.0))
    ]
    assert [(*min(q), *max(q)) for q in painted] == [
        pytest.approx([int(2 * v + 0.5) for v in rect], abs=1e-3) for rect in expected
    ]


@pytest.mark.usefixtures("font")
def test_painted_cells_follow_the_grid_when_it_moves() -> None:
    screen = Screen("\u2588\u2588", LuxTheme.dark())

    screen.paint((40.0, 64.0))

    expected = [screen.cell_part(col, 0, _FULL) for col in range(2)]
    assert screen.painted() == Counter(set().union(*expected))


# A half block in the colour asked for, then a full one in the theme's own.
_KEPT = "\u2584\x1b[0m\u2588"
_ORIGIN = (16.3, 32.7)


def _unchanged(grid: CellGrid) -> CellGrid:
    return grid


def _wider(grid: CellGrid) -> CellGrid:
    return dataclasses.replace(grid, cell_w=13.0)


def _taller(grid: CellGrid) -> CellGrid:
    return dataclasses.replace(grid, cell_h=21.0)


def _denser(grid: CellGrid) -> CellGrid:
    return dataclasses.replace(grid, pixel_scale=2.0)


@pytest.mark.usefixtures("font")
@pytest.mark.parametrize(
    ("origin", "reshape"),
    [
        ((40.3, 32.7), _unchanged),
        ((16.3, 64.7), _unchanged),
        (_ORIGIN, _wider),
        (_ORIGIN, _taller),
        (_ORIGIN, _denser),
    ],
    ids=["moved across", "moved down", "cell width", "cell height", "pixel scale"],
)
def test_kept_rectangles_are_dropped_when_the_grid_changes(
    origin: tuple[float, float], reshape: Callable[[CellGrid], CellGrid]
) -> None:
    kept = Screen(_KEPT, LuxTheme.dark(), origin=_ORIGIN)
    fresh = Screen(_KEPT, LuxTheme.dark(), origin=_ORIGIN)

    kept.paint(origin, reshape)
    fresh.wear(LuxTheme.light())  # rebuild every row, so nothing is kept
    fresh.wear(LuxTheme.dark())
    fresh.paint(origin, reshape)

    assert kept.ink() == fresh.ink()


@pytest.mark.usefixtures("font")
def test_kept_rectangles_are_dropped_when_the_row_changes() -> None:
    screen = Screen("\u2584", LuxTheme.dark())

    screen.feed("\r\u2580")
    screen.paint((16.0, 32.0))

    assert screen.painted() == Counter(screen.cell_part(0, 0, (0, 0, 8, 4)))


@pytest.mark.usefixtures("font")
def test_kept_rectangles_are_dropped_when_the_theme_changes() -> None:
    kept = Screen("\x1b[0m\u2588", LuxTheme.dark())
    fresh = Screen("\x1b[0m\u2588", LuxTheme.light())

    kept.wear(LuxTheme.light())
    kept.paint((16.0, 32.0))

    assert kept.colours == fresh.colours


# Dot n of U+2800+mask is bit n-1: (column, row) in the two-by-four cell.
_DOTS = ((0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (1, 2), (0, 3), (1, 3))


def _dot(column: int, row: int) -> tuple[float, float, float, float]:
    """Return one dot in eighths of a cell, centred in its eighth of the cell."""
    left, top = 4 * column + 1, 2 * row + 0.5
    return (left, top, left + 2, top + 1)


def _expected(screen: Screen, col: int, mask: int) -> set[tuple[int, int]]:
    parts = [_dot(*place) for bit, place in enumerate(_DOTS) if mask & (1 << bit)]
    return set().union(*(screen.cell_part(col, 0, part) for part in parts))


@pytest.mark.parametrize("mask", [1 << n for n in range(8)] + [0x47, 0xC0, 0xFF])
@pytest.mark.usefixtures("font")
def test_a_braille_character_paints_exactly_its_dots(mask: int) -> None:
    screen = Screen(chr(0x2800 + mask), LuxTheme.dark())

    assert screen.painted() == Counter(_expected(screen, 0, mask))


@pytest.mark.usefixtures("font")
def test_a_blank_braille_character_paints_nothing_and_keeps_its_cell() -> None:
    screen = Screen("\u2800\u2801\u2800", LuxTheme.dark())

    assert screen.painted() == Counter(_expected(screen, 1, 0x01))


# Symbols JetBrains Mono lacks, wider than a cell in the fallback face.
_WIDE = ("\u21ba", "\u21b9")


@pytest.fixture
def wide_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    """Merge a face whose shapes are wider than a cell, on every platform."""
    monkeypatch.setattr(
        FallbackFonts, "FACES", (FallbackFace(str(FontLoader.SYMBOLS)),)
    )


def _columns(screen: Screen) -> list[tuple[float, float]]:
    """Return the left and right of each inked glyph, in cells."""
    ink, grid = screen.ink(), screen.grid
    quads = [ink[i : i + 4] for i in range(0, len(ink), 4)]
    return [
        (
            (min(x for x, _ in quad) - grid.origin.x) / grid.cell_w,
            (max(x for x, _ in quad) - grid.origin.x) / grid.cell_w,
        )
        for quad in quads
    ]


def _assert_in_cells(screen: Screen, cells: list[tuple[int, int]]) -> None:
    """Each glyph lies in its (first column, width), within a pixel of its edges."""
    spans = _columns(screen)
    # a shrunk glyph is scaled by a fraction of a pixel after it is baked
    slack = 1.05 / screen.grid.cell_w
    assert len(spans) == len(cells)
    for (left, right), (col, width) in zip(spans, cells, strict=True):
        assert col - slack <= left <= right <= col + width + slack, spans


@pytest.mark.parametrize("glyph", [*_WIDE, "\u25a0", "\u25b2", "\u25bc"], ids=ascii)
@pytest.mark.usefixtures("wide_fallback", "font")
def test_a_wide_shape_in_one_cell_stays_inside_it(glyph: str) -> None:
    screen = Screen(f"ab{glyph}{glyph}cd", LuxTheme.dark())

    _assert_in_cells(screen, [(col, 1) for col in range(6)])


@pytest.mark.usefixtures("wide_fallback", "font")
def test_a_wide_character_keeps_its_two_cells() -> None:
    screen = Screen("\uff2dx", LuxTheme.dark())

    _assert_in_cells(screen, [(0, 2), (2, 1)])


@pytest.mark.usefixtures("wide_fallback", "font")
def test_a_letter_with_a_combining_accent_stays_in_its_cell() -> None:
    screen = Screen("\x1b[?2027he\u0301x", LuxTheme.dark())

    spans = _columns(screen)

    assert max(right for _, right in spans[:-1]) <= 1.0 + 1.0 / screen.grid.cell_w
    assert 1.0 - 1.0 / screen.grid.cell_w <= spans[-1][0]


@pytest.mark.usefixtures("font")
def test_letters_stay_evenly_spaced_on_a_dense_display_beside_an_accent() -> None:
    imgui.get_io().display_framebuffer_scale = imgui.ImVec2(2.0, 2.0)

    plain = _columns(Screen("n" * 16, LuxTheme.dark()))
    accented = _columns(Screen("n" * 15 + "\u00e9", LuxTheme.dark()))

    assert [left for left, _ in accented[:15]] == [left for left, _ in plain[:15]]


def _calls(
    text: str,
    *,
    cell: float | None = None,
    bold: bool = False,
    italic: bool = False,
) -> list[tuple[str, int]]:
    """Return each call made to draw ``text``, with the cell it starts in."""
    imgui.new_frame()
    imgui.push_font(TerminalFont.font, TerminalFont.size)
    cell_w = cell or CellGrid.for_current_font(imgui.ImVec2(0, 0)).cell_w
    canvas = Mock()
    run = Run(0, text, len(text), _INK, bold, italic)
    CellText().draw(canvas, cell_w, imgui.ImVec2(0, 0), 0, run)
    imgui.pop_font()
    imgui.end_frame()
    made = []
    for call in canvas.add_text.call_args_list:
        # (at, ink, text), or (font, size, at, ink, text) for a shrunk glyph
        at, drawn = call.args[-3], call.args[-1]
        made.append((drawn, round(at.x / cell_w)))
    return made


@pytest.mark.usefixtures("wide_fallback", "font")
def test_glyphs_that_fit_their_cells_are_drawn_in_one_call() -> None:
    assert _calls("nn\u2014\u00e9nn") == [("nn\u2014\u00e9nn", 0)]


@pytest.mark.usefixtures("wide_fallback", "font")
def test_a_wide_glyph_is_drawn_apart_from_the_stretches_beside_it() -> None:
    drawn = _calls("a\u00e9\u21ba\u00e9b")

    assert [text for text, _ in drawn] == ["a\u00e9", "\u21ba", "\u00e9b"]
    assert [drawn[0][1], drawn[2][1]] == [0, 3]


@pytest.mark.usefixtures("font")
def test_a_glyph_narrower_than_its_cell_ends_the_stretch() -> None:
    cell = 40.0  # every glyph is narrower than this

    assert _calls("\u00e9\u00e9", cell=cell) == [("\u00e9", 0), ("\u00e9", 1)]


@pytest.mark.parametrize("density", [1.0, 2.0], ids=["1x", "2x"])
@pytest.mark.usefixtures("font")
def test_a_shrunk_letter_stands_on_the_baseline_of_its_neighbours(
    density: float,
) -> None:
    imgui.get_io().display_framebuffer_scale = imgui.ImVec2(density, density)
    screen = Screen("H\u00c9", LuxTheme.dark())

    # cells too narrow for the accented letter, so it shrinks to one
    screen.paint(
        (16.0, 32.0),
        lambda grid: dataclasses.replace(grid, cell_w=grid.cell_w * 0.7),
    )

    ink = screen.ink()
    plain, shrunk = (max(y for _, y in ink[i : i + 4]) for i in (0, 4))
    assert shrunk == pytest.approx(plain, abs=0.5)


def _vertices(text: CellText, density: float) -> list[tuple[float, float]]:
    """Return the vertices ``text`` makes for a wide-fallback line at ``density``."""
    imgui.get_io().display_framebuffer_scale = imgui.ImVec2(density, density)
    imgui.new_frame()
    imgui.set_next_window_pos(imgui.ImVec2(0, 0))  # or the line is clipped away
    imgui.set_next_window_size(imgui.ImVec2(800, 600))
    imgui.begin("terminal")
    imgui.push_font(TerminalFont.font, TerminalFont.size)
    cell_w = CellGrid.for_current_font(imgui.ImVec2(0, 0)).cell_w
    line = _WIDE[0] * 40 + "|"
    dl = imgui.get_window_draw_list()
    first = len(dl.vtx_buffer)
    run = Run(0, line, len(line), _INK)
    text.draw(dl, cell_w, imgui.ImVec2(16, 32), 0xFF0000FF, run)
    buffer = dl.vtx_buffer
    made = [(buffer[i].pos.x, buffer[i].pos.y) for i in range(first, len(buffer))]
    imgui.pop_font()
    imgui.end()
    imgui.end_frame()
    return made


@pytest.fixture
def same_cell_at_both_densities(
    wide_fallback: None, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    """Load the fonts at 14 px: 8 px cells at 1x and 2x, unlike the wide glyphs."""
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(800.0, 600.0)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    io.fonts.add_font_default_bitmap()  # named, so the density cannot change it
    monkeypatch.setattr(TerminalFont, "font", None)
    monkeypatch.setattr(TerminalFont, "_styles", {})
    monkeypatch.setattr(TerminalFont, "_em", 14.0)
    TerminalFont.clear()
    TerminalFont.wear(TerminalFace.named("jetbrains_mono"))
    yield
    imgui.destroy_context()


@pytest.mark.usefixtures("same_cell_at_both_densities")
def test_a_glyph_is_measured_again_when_the_display_density_changes() -> None:
    moved = CellText()
    _vertices(moved, 1.0)

    expected = _vertices(CellText(), 2.0)

    assert len(expected) == 41 * 4  # every glyph was drawn
    assert _vertices(moved, 2.0) == expected


@pytest.mark.usefixtures("font")
def test_bold_text_is_drawn_once() -> None:
    plain = Screen("bold", LuxTheme.dark()).ink()

    bold = Screen("\x1b[1mbold", LuxTheme.dark()).ink()

    assert len(bold) == len(plain) == 4 * 4  # a quad a letter


@pytest.mark.parametrize("sgr", ["1", "3", "1;3"])
@pytest.mark.usefixtures("font")
def test_styled_text_has_shapes_of_its_own_in_the_same_cells(sgr: str) -> None:
    plain = Screen("Hamburg", LuxTheme.dark())

    styled = Screen(f"\x1b[{sgr}mHamburg", LuxTheme.dark())

    assert styled.ink() != plain.ink()
    _assert_in_cells(styled, [(col, 1) for col in range(7)])


@pytest.mark.parametrize("sgr", ["1", "3", "1;3"])
@pytest.mark.usefixtures("wide_fallback", "font")
def test_a_wide_symbol_in_styled_text_stays_in_its_cell(sgr: str) -> None:
    plain_first = f"{_WIDE[0]}\x1b[{sgr}ma{_WIDE[0]}{_WIDE[0]}b"

    screen = Screen(plain_first, LuxTheme.dark())

    _assert_in_cells(screen, [(col, 1) for col in range(5)])


@pytest.mark.parametrize("bold", [False, True], ids=["", "bold"])
@pytest.mark.parametrize("italic", [False, True], ids=["", "italic"])
@pytest.mark.usefixtures("font")
def test_a_letter_that_leans_out_of_its_cell_keeps_its_size(
    bold: bool, italic: bool
) -> None:
    drawn = _calls("a\u0416a", bold=bold, italic=italic)

    assert [text for text, _ in drawn] == ["a\u0416a"]


@pytest.mark.parametrize("bold", [False, True], ids=["", "bold"])
@pytest.mark.parametrize("italic", [False, True], ids=["", "italic"])
@pytest.mark.usefixtures("font")
def test_a_symbol_that_leans_out_of_its_cell_is_drawn_apart_to_fit(
    bold: bool, italic: bool
) -> None:
    drawn = _calls("a\u232ba", bold=bold, italic=italic)

    assert [text for text, _ in drawn] == ["a", "\u232b", "a"]


# Marks as wide as their cell: dashes, ellipsis, arrows, then solid shapes.
_FULL_WIDTH = "\u2014\u2026\u2190\u2191\u2192\u2193\u25cf\u25a0\u25b2\u25bc"


@pytest.fixture(params=[13.0, 16.0], ids=["macOS", "Linux"])
def platform_size(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Draw the terminal at the pixels one platform gives its points."""
    monkeypatch.setattr(TerminalFont, "_em", request.param)


@pytest.mark.parametrize(
    ("font", "density"),
    [(1.0, 1.0), (1.25, 1.0), (1.5, 1.0), (1.75, 1.0), (2.0, 1.0), (1.0, 2.0)],
    indirect=["font"],
    ids=["100%", "125%", "150%", "175%", "200%", "2x framebuffer"],
)
@pytest.mark.usefixtures("platform_size", "font")
def test_a_full_width_mark_is_drawn_with_the_text_beside_it(density: float) -> None:
    imgui.get_io().display_framebuffer_scale = imgui.ImVec2(density, density)

    drawn = {glyph: _calls(f"n{glyph}{glyph}n") for glyph in _FULL_WIDTH}

    assert drawn == {glyph: [(f"n{glyph}{glyph}n", 0)] for glyph in _FULL_WIDTH}


@pytest.mark.parametrize("glyph", ["\u25a0", "\u25b2", "\u25bc"], ids=ascii)
@pytest.mark.usefixtures("platform_size", "font")
def test_a_shape_of_a_fallback_face_shrinks_to_one_cell(glyph: str) -> None:
    symbols = imgui.get_io().fonts.add_font_from_file_ttf(str(FontLoader.SYMBOLS), 16.0)
    imgui.new_frame()
    with TerminalFont.worn():
        cell_w = CellGrid.for_current_font(imgui.ImVec2(0, 0)).cell_w
        imgui.push_font(symbols, 0.0)
        size = imgui.get_font_size()
        face = symbols.get_font_baked(size).find_glyph(ord(glyph))
        fit = GlyphFit.measure(glyph, size, cell_w)
        imgui.pop_font()
    imgui.end_frame()

    assert face.advance_x > cell_w
    assert fit.scale * face.advance_x <= cell_w + 0.01
