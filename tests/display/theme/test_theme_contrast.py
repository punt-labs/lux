"""What a theme draws on its background can be read there."""

from __future__ import annotations

import pytest

from punt_lux.display.theme.lux_theme import LuxTheme

_READABLE = 4.5  # WCAG's ratio for body text


def _luminance(rgb: tuple[float, ...]) -> float:
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast(one: tuple[int, int, int], other: tuple[int, int, int]) -> float:
    high, low = sorted(
        (_luminance(tuple(c / 255 for c in rgb)) for rgb in (one, other)), reverse=True
    )
    return (high + 0.05) / (low + 0.05)


@pytest.mark.parametrize("theme", LuxTheme.offered(), ids=lambda t: t.name)
def test_text_and_cursor_read_on_the_background(theme: LuxTheme) -> None:
    colours = theme.terminal

    for rgb in (colours.foreground, colours.cursor):
        assert _contrast(rgb, colours.background) >= _READABLE


@pytest.mark.parametrize("theme", LuxTheme.offered(), ids=lambda t: t.name)
def test_borders_and_names_stand_off_the_background(theme: LuxTheme) -> None:
    background = theme.terminal.background

    for colour in (theme.active_border, theme.inactive_name):
        rgb = colour.as_tuple()[:3]
        seen = (round(rgb[0] * 255), round(rgb[1] * 255), round(rgb[2] * 255))
        assert _contrast(seen, background) >= _READABLE
