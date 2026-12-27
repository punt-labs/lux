"""Double box lines join from cell to cell, whatever font the terminal has."""

from __future__ import annotations

import unicodedata

import pytest

from punt_lux.display.theme.lux_theme import LuxTheme
from tests.display.terminal.test_block_elements import Screen, font

__all__ = ["font"]

_GLYPHS = [chr(c) for c in range(0x2550, 0x256D)]
_SIDES = {
    "LEFT": ("left",),
    "RIGHT": ("right",),
    "UP": ("up",),
    "DOWN": ("down",),
    "HORIZONTAL": ("left", "right"),
    "VERTICAL": ("up", "down"),
}
# Strokes that do not touch: a double line is two, and each tee cuts one of them.
_PARTS = {
    "\u2550": 2,
    "\u2551": 2,
    "\u256c": 4,
    **dict.fromkeys("\u2554\u2557\u255a\u255d", 2),
    **dict.fromkeys("\u255f\u2562\u2564\u2567", 2),  # a single line on one side
    **dict.fromkeys("\u2560\u2563\u2566\u2569", 3),
}

type _Pixels = set[tuple[int, int]]


def _arms(glyph: str) -> dict[str, str]:
    """The straight line each arm must look like, read from the character's name."""
    arms: dict[str, str] = {}
    lines = ""
    for clause in unicodedata.name(glyph).removeprefix("BOX DRAWINGS ").split(" AND "):
        words = clause.split()
        if "DOUBLE" in words or "SINGLE" in words:
            lines = "\u2550\u2551" if "DOUBLE" in words else "\u2500\u2502"
        for word in words:
            for side in _SIDES.get(word, ()):
                arms[side] = lines[side in {"up", "down"}]
    return arms


def _painted(text: str) -> _Pixels:
    """Return the pixels ``text`` paints, which must all be inside its cells."""
    screen = Screen(f"\r\n {text}", LuxTheme.dark())
    painted = set(screen.painted())
    cells = {
        pixel
        for column in range(1, 1 + len(text))
        for pixel in screen.cell_part(column, 1, (0, 0, 8, 8))
    }
    assert painted <= cells, "paints outside its cells"
    return painted


def _edge(glyph: str, side: str) -> set[int]:
    """Where along one side of its cell ``glyph`` paints."""
    screen = Screen(f"\r\n {glyph}", LuxTheme.dark())
    cell = screen.cell_part(1, 1, (0, 0, 8, 8))
    across = 0 if side in {"left", "right"} else 1
    at = (min if side in {"left", "up"} else max)(p[across] for p in cell)
    return {p[1 - across] for p in _painted(glyph) if p[across] == at}


def _parts(pixels: _Pixels) -> int:
    """Return how many separate strokes ``pixels`` make."""
    left, parts = set(pixels), 0
    while left:
        parts += 1
        reached = [left.pop()]
        while reached:
            x, y = reached.pop()
            near = {(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)} & left
            left -= near
            reached += near
    return parts


@pytest.mark.usefixtures("font")
@pytest.mark.parametrize("glyph", _GLYPHS, ids=ascii)
def test_each_arm_meets_its_neighbour_as_a_straight_line_does(glyph: str) -> None:
    arms = _arms(glyph)

    edges = {side: _edge(glyph, side) for side in ("left", "right", "up", "down")}

    assert edges == {
        side: _edge(arms[side], side) if side in arms else set() for side in edges
    }


@pytest.mark.usefixtures("font")
@pytest.mark.parametrize("glyph", _GLYPHS, ids=ascii)
def test_the_strokes_touch_only_where_the_character_joins_them(glyph: str) -> None:
    assert _parts(_painted(glyph)) == _PARTS.get(glyph, 1)


@pytest.mark.usefixtures("font")
def test_a_row_of_double_lines_has_no_gap_between_cells() -> None:
    row = _painted("\u2554" + "\u2550" * 6 + "\u2557")

    assert _parts(row) == 2
