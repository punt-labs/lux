"""Powerline separators fill their cells, and icons stand in the middle of theirs."""

from __future__ import annotations

from collections.abc import Iterator
from math import floor

import numpy as np
import pytest
from imgui_bundle import imgui
from numpy.typing import NDArray

from punt_lux.display.terminal.font import TerminalFont
from punt_lux.display.terminal.terminal_face import TerminalFace
from punt_lux.display.theme.lux_theme import LuxTheme
from tests.display.terminal.test_block_elements import Screen

type Box = tuple[float, float, float, float]
type Coverage = NDArray[np.float64]  # how much of each pixel is inked, by row

_ORIGIN = (16.3, 32.7)  # between device pixels, as a tile often is
# Chevrons, arcs and slants, each a line from the top of the cell to the bottom.
_THIN = "\ue0b1\ue0b3\ue0b5\ue0b7\ue0b9\ue0bb\ue0bd\ue0bf"
# Two that JetBrains Mono draws itself, then shapes only the icon face has.
_SOLID = "\ue0b0\ue0b2\ue0b4\ue0b6\ue0b8\ue0ba\ue0bc\ue0be\ue0c0\ue0d2"
_SEPARATORS = _SOLID + _THIN
# The last is much narrower than its cell.
_ICONS = "\uf418\uf07c\ue5ff\U000f0219\uf129"
_LEFT, _RIGHT = 0, -1  # columns, where a separator joins its neighbour
_TOP, _BOTTOM = 0, -1  # rows, where it joins the line above or below


@pytest.fixture(
    params=[(1.0, 13.0), (2.0, 13.0), (1.0, 16.0), (1.0, 32.0)],
    ids=["1x", "2x", "linux", "large"],
)
def density(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> Iterator[float]:
    """Load the terminal font on a display with this many device pixels a pixel."""
    scale, em = request.param
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(800.0, 600.0)
    io.display_framebuffer_scale = imgui.ImVec2(scale, scale)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    io.fonts.add_font_default_bitmap()  # named, so the density cannot change it
    monkeypatch.setattr(TerminalFont, "font", None)
    monkeypatch.setattr(TerminalFont, "_styles", {})
    monkeypatch.setattr(TerminalFont, "size", TerminalFont.size)
    face = TerminalFace.named("jetbrains_mono")
    TerminalFont.clear()
    TerminalFont.wear(face)
    # worn at another size once loaded, so the icons grow with the text
    monkeypatch.setattr(TerminalFont, "_em", em)
    TerminalFont.wear(face)
    yield scale
    imgui.destroy_context()


def _boxes(screen: Screen) -> list[Box]:
    """Return the left, top, right and bottom of each quad in the text colour."""
    ink = screen.ink()
    quads = [ink[i : i + 4] for i in range(0, len(ink), 4)]
    return [(*min(quad), *max(quad)) for quad in quads]


def _cell(screen: Screen, col: int, row: int, density: float) -> Box:
    """Return a cell with its edges on device pixels, as backgrounds are painted."""
    x, y = screen.grid.origin.x, screen.grid.origin.y
    w, h = screen.grid.cell_w, screen.grid.cell_h
    edges = (x + col * w, y + row * h, x + (col + 1) * w, y + (row + 1) * h)
    left, top, right, bottom = (floor(v * density + 0.5) / density for v in edges)
    return (left, top, right, bottom)


def _sampled(place: Box, wide: int, tall: int) -> Coverage:
    """Stretch a place in the atlas over pixels, blending texels as a GPU does."""
    atlas = imgui.get_io().fonts.tex_data
    texels = np.array(atlas.get_pixels_array(), dtype=np.float64)
    alpha = texels.reshape(atlas.height, atlas.width, -1)[..., -1] / 255.0
    left, top, right, bottom = place
    x = (left + (np.arange(wide) + 0.5) / wide * (right - left)) * atlas.width - 0.5
    y = (top + (np.arange(tall) + 0.5) / tall * (bottom - top)) * atlas.height - 0.5
    # an atlas has a border, but a wrong place may start at its very edge
    col = np.clip(np.floor(x).astype(int), 0, atlas.width - 2)
    row = np.clip(np.floor(y).astype(int), 0, atlas.height - 2)
    across, down = x - col, (y - row)[:, None]
    upper = alpha[row][:, col] * (1 - across) + alpha[row][:, col + 1] * across
    lower = alpha[row + 1][:, col] * (1 - across) + alpha[row + 1][:, col + 1] * across
    blended: Coverage = upper * (1 - down) + lower * down
    return blended


def _painted(glyph: str, sgr: str, density: float) -> Coverage:
    """Return the device pixels that ``glyph`` paints."""
    screen = Screen(f"{sgr}{glyph}", LuxTheme.dark(), _ORIGIN)
    screen.paint(_ORIGIN)  # the first frame can grow the atlas, moving every glyph
    ((left, top, right, bottom),) = _boxes(screen)
    places = screen.atlas_places
    wide, tall = round((right - left) * density), round((bottom - top) * density)
    return _sampled((*min(places), *max(places)), wide, tall)


def _shape(glyph: str, like: Coverage) -> Coverage:
    """Return ``glyph`` stretched over as many pixels, from a much larger drawing."""
    tall, wide = like.shape
    imgui.new_frame()
    imgui.push_font(TerminalFont.font, TerminalFont.size)
    face = imgui.get_font().get_font_baked(300.0).find_glyph(ord(glyph))
    fine = _sampled((face.u0, face.v0, face.u1, face.v1), wide * 8, tall * 8)
    imgui.pop_font()
    imgui.end_frame()
    shape: Coverage = fine.reshape(tall, 8, wide, 8).mean(axis=(1, 3))
    return shape


@pytest.mark.parametrize("sgr", ["", "\x1b[1m", "\x1b[3m"], ids=["", "bold", "italic"])
@pytest.mark.parametrize("glyph", _SEPARATORS, ids=ascii)
def test_a_separator_fills_its_cell_edge_to_edge(
    glyph: str, sgr: str, density: float
) -> None:
    screen = Screen(f"\r\n{sgr} {glyph}{glyph}", LuxTheme.dark(), _ORIGIN)

    expected = [_cell(screen, col, 1, density) for col in (1, 2)]

    assert _boxes(screen) == [pytest.approx(cell, abs=1e-3) for cell in expected]


@pytest.mark.usefixtures("density")
def test_a_separator_meets_the_background_beside_it() -> None:
    screen = Screen("\x1b[48;2;255;0;0m \x1b[49m\ue0b4", LuxTheme.dark(), _ORIGIN)

    background, separator = _boxes(screen)

    assert separator[0] == pytest.approx(background[2], abs=1e-3)
    assert separator[1::2] == pytest.approx(background[1::2], abs=1e-3)


@pytest.mark.parametrize("sgr", ["", "\x1b[1m", "\x1b[3m"], ids=["", "bold", "italic"])
@pytest.mark.parametrize(
    ("glyph", "side"),
    [
        ("\ue0b0", _LEFT),
        ("\ue0b2", _RIGHT),
        ("\ue0b4", _LEFT),
        ("\ue0b6", _RIGHT),
        ("\ue0b8", _LEFT),
        ("\ue0ba", _RIGHT),
        ("\ue0c0", _LEFT),
    ],
    ids=ascii,
)
def test_a_separator_is_solid_where_it_joins_its_neighbour(
    glyph: str, side: int, sgr: str, density: float
) -> None:
    joining = _painted(glyph, sgr, density)[:, side]

    # the shapes taper at the top and bottom of the cell
    quarter = len(joining) // 4
    assert joining[quarter:-quarter].min() > 0.98


@pytest.mark.parametrize(
    ("glyph", "flat", "corner"),
    [
        ("\ue0b8", _BOTTOM, _LEFT),
        ("\ue0ba", _BOTTOM, _RIGHT),
        ("\ue0bc", _TOP, _LEFT),
        ("\ue0be", _TOP, _RIGHT),
    ],
    ids=ascii,
)
def test_a_slanted_separator_is_solid_along_the_top_or_bottom(
    glyph: str, flat: int, corner: int, density: float
) -> None:
    edge = _painted(glyph, "", density)[flat]

    half = len(edge) // 2  # the slant cuts the far corner
    assert (edge[:half] if corner == _LEFT else edge[-half:]).min() > 0.98


@pytest.mark.parametrize(
    ("glyph", "outer"), [("\ue0b4", _RIGHT), ("\ue0b6", _LEFT)], ids=ascii
)
def test_the_outer_corners_of_a_rounded_separator_are_empty(
    glyph: str, outer: int, density: float
) -> None:
    edge = _painted(glyph, "", density)[:, outer]

    assert max(edge[0], edge[-1]) < 0.05


@pytest.mark.parametrize("glyph", _SOLID, ids=ascii)
def test_a_solid_separator_keeps_its_shape(glyph: str, density: float) -> None:
    painted = _painted(glyph, "", density)

    assert np.abs(painted - _shape(glyph, painted)).mean() < 0.08


@pytest.mark.parametrize("glyph", _THIN, ids=ascii)
def test_a_thin_separator_is_an_unbroken_line(glyph: str, density: float) -> None:
    painted = _painted(glyph, "", density)

    share = painted.sum(axis=1) / _shape(glyph, painted).sum(axis=1)
    # a row much lighter than its neighbours reads as a gap, so the line as dots
    assert share.min() > 0.5
    assert share.max() < 1.5


@pytest.mark.parametrize("glyph", _THIN, ids=ascii)
def test_a_thin_separator_runs_where_its_shape_does(glyph: str, density: float) -> None:
    painted = _painted(glyph, "", density)

    columns = np.arange(painted.shape[1])
    middles, expected = (
        (rows * columns).sum(axis=1) / rows.sum(axis=1)
        for rows in (painted, _shape(glyph, painted))
    )
    assert np.abs(middles - expected).max() < 1.0  # device pixels


@pytest.mark.parametrize("glyph", _ICONS, ids=ascii)
def test_an_icon_draws_its_own_glyph(glyph: str, density: float) -> None:
    painted = _painted(glyph, "", density)

    # a few pixels wide, so its edges fall elsewhere than in a larger drawing
    likeness = np.corrcoef(painted.ravel(), _shape(glyph, painted).ravel())[0, 1]
    assert likeness > 0.6


@pytest.mark.parametrize("glyph", _ICONS, ids=ascii)
def test_an_icon_stands_in_the_middle_of_its_cell(glyph: str, density: float) -> None:
    screen = Screen(glyph, LuxTheme.dark(), _ORIGIN)

    ((left, top, right, bottom),) = _boxes(screen)

    cell = _cell(screen, 0, 0, density)
    pixel = 1.0 / density
    assert (left + right) / 2 == pytest.approx((cell[0] + cell[2]) / 2, abs=pixel)
    assert (top + bottom) / 2 == pytest.approx((cell[1] + cell[3]) / 2, abs=pixel)
    assert cell[0] <= left < right <= cell[2]


@pytest.mark.parametrize("glyph", _ICONS, ids=ascii)
def test_an_icon_is_as_large_as_its_cell_allows(glyph: str, density: float) -> None:
    screen = Screen(glyph, LuxTheme.dark(), _ORIGIN)

    ((left, top, right, bottom),) = _boxes(screen)

    # as wide as the cell, or three quarters as tall, to a device pixel or so
    spare_across = screen.grid.cell_w - (right - left)
    spare_down = 0.75 * screen.grid.cell_h - (bottom - top)
    assert -0.01 <= min(spare_across, spare_down) <= 1.5 / density
