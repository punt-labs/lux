"""A plot of ten series gives each its own colour, readable on the frame."""

from __future__ import annotations

from itertools import combinations

import pytest

from punt_lux.display.terminal.legible_text import LegibleText
from punt_lux.display.theme.palette import Palette

_THEMES = {"dark": Palette.dark(), "light": Palette.light()}
# WCAG's minimum for a graphical object against what is behind it.
_MINIMUM = 3.0
# Least distance between two series in RGB, far enough to tell their lines apart.
_APART = 60.0


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_ten_series_colours_are_apart_and_read_on_the_frame(theme: str) -> None:
    palette = _THEMES[theme]
    series = [colour.bytes for colour in palette.series]

    assert len(series) == 10
    assert series[:4] == [
        c.bytes for c in (palette.link, palette.ok, palette.warning, palette.error)
    ]
    faint = [
        c for c in series if LegibleText(c, palette.frame.bytes).contrast() < _MINIMUM
    ]
    assert faint == []
    close = [
        (a, b)
        for a, b in combinations(series, 2)
        if sum((x - y) ** 2 for x, y in zip(a, b, strict=True)) < _APART**2
    ]
    assert close == []
