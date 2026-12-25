"""Box lines that meet agree in position and width, and stay in their cells."""

from __future__ import annotations

import unicodedata

import pytest

from punt_lux.display.theme.lux_theme import LuxTheme
from tests.display.terminal.test_block_elements import Screen, font

__all__ = ["font"]

_PAINTED = [
    chr(c)
    for c in (*range(0x2500, 0x2504), *range(0x250C, 0x254C), *range(0x2574, 0x2580))
]
# The straight line of each weight an arm on that side must look like.
_STRAIGHT = {
    "left": "\u2500\u2501",
    "right": "\u2500\u2501",
    "up": "\u2502\u2503",
    "down": "\u2502\u2503",
}


def _arms(glyph: str) -> dict[str, str]:
    """The straight line each arm matches, read from the character's name."""
    arms: dict[str, str] = {}
    weight = "LIGHT"
    for clause in unicodedata.name(glyph).removeprefix("BOX DRAWINGS ").split(" AND "):
        words = clause.split()
        weight = next((w for w in words if w in {"LIGHT", "HEAVY"}), weight)
        sides = {
            "HORIZONTAL": ("left", "right"),
            "VERTICAL": ("up", "down"),
        }
        for word in words:
            for side in sides.get(word, (word.lower(),)):
                if side in _STRAIGHT:
                    arms[side] = _STRAIGHT[side][weight == "HEAVY"]
    return arms


def _edge(glyph: str, side: str) -> set[int]:
    """Where along one side of its cell ``glyph`` paints."""
    screen = Screen(f"\r\n {glyph}", LuxTheme.dark())
    cell = screen.cell_part(1, 1, (0, 0, 8, 8))
    painted = set(screen.painted())
    assert painted <= cell, "paints outside its cell"
    across, pick = (0, 1) if side in {"left", "right"} else (1, 0)
    end = min if side in {"left", "up"} else max
    at = end(p[across] for p in cell)
    return {p[pick] for p in painted if p[across] == at}


@pytest.mark.usefixtures("font")
@pytest.mark.parametrize("glyph", _PAINTED, ids=ascii)
def test_each_arm_meets_its_neighbour_as_a_straight_line_does(glyph: str) -> None:
    arms = _arms(glyph)

    edges = {side: _edge(glyph, side) for side in _STRAIGHT}

    assert edges == {
        side: _edge(arms[side], side) if side in arms else set() for side in _STRAIGHT
    }


@pytest.mark.usefixtures("font")
def test_a_heavy_line_is_wider_than_a_light_one() -> None:
    assert len(_edge("\u2503", "up")) > len(_edge("\u2502", "up")) > 0


def _middle(values: list[float]) -> float:
    return (min(values) + max(values)) / 2


@pytest.mark.usefixtures("font")
@pytest.mark.parametrize(
    ("corner", "right", "down"),
    [("\u256d", 1, 1), ("\u256e", 0, 1), ("\u256f", 0, 0), ("\u2570", 1, 0)],
    ids=ascii,
)
def test_a_rounded_corner_ends_on_the_straight_lines_it_meets(
    corner: str, right: int, down: int
) -> None:
    screen = Screen(f"\r\n {corner}", LuxTheme.dark())
    across, along = (
        Screen(f"\r\n {line}", LuxTheme.dark()).ink() for line in ("\u2500", "\u2502")
    )
    ink, origin, grid = screen.ink(), screen.grid.origin, screen.grid
    side = origin.x + (1 + right) * grid.cell_w  # where the arm leaves the cell
    end = origin.y + (1 + down) * grid.cell_h

    at_side = [y for x, y in ink if abs(x - side) <= 0.5]
    at_end = [x for x, y in ink if abs(y - end) <= 0.5]

    assert (_middle(at_side), _middle(at_end)) == pytest.approx(
        (_middle([y for _, y in across]), _middle([x for x, _ in along])), abs=0.5
    )


@pytest.mark.usefixtures("font")
@pytest.mark.parametrize("corner", ["\u256d", "\u256e", "\u256f", "\u2570"], ids=ascii)
def test_no_vertex_of_a_rounded_corner_goes_past_its_cell(corner: str) -> None:
    screen = Screen(f"\r\n {corner}", LuxTheme.dark())
    low, high = screen.grid.on_pixel(1, 1), screen.grid.on_pixel(2, 2)

    past = [
        (x, y)
        for x, y in screen.ink()
        if not (low.x - 0.01 <= x <= high.x + 0.01)
        or not (low.y - 0.01 <= y <= high.y + 0.01)
    ]

    assert past == []
