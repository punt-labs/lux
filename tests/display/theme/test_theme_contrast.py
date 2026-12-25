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
def test_the_selected_border_and_names_stand_off_the_frame(theme: LuxTheme) -> None:
    background = theme.palette.frame.bytes

    for colour in (
        theme.border_for(is_selected=True),
        theme.name_for(is_selected=True),
    ):
        assert _contrast(colour.bytes, background) >= _READABLE
    assert _contrast(theme.name_for(is_selected=False).bytes, background) >= _READABLE


# Text roles, and the surfaces each is drawn on.
_DRAWN_ON = {
    "text": (
        "frame",
        "floating",
        "title",
        "bar",
        "hover",
        "header",
        "alt_row",
    ),
    "dim": ("frame", "floating", "bar", "hover"),
    "ok": ("frame", "floating", "alt_row"),
    "warning": ("frame", "floating", "alt_row"),
    "link": ("frame", "floating", "alt_row"),
    "error": ("frame", "floating", "alt_row"),
    "on_ink": ("ink",),
}


@pytest.mark.parametrize("theme", LuxTheme.offered(), ids=lambda t: t.name)
@pytest.mark.parametrize("role", _DRAWN_ON)
def test_each_text_colour_reads_where_it_is_drawn(theme: LuxTheme, role: str) -> None:
    colour = getattr(theme.palette, role).bytes

    for surface in _DRAWN_ON[role]:
        under = getattr(theme.palette, surface).bytes
        assert _contrast(colour, under) >= _READABLE, surface


@pytest.mark.parametrize("theme", LuxTheme.offered(), ids=lambda t: t.name)
def test_the_terminal_wears_the_frame_colour(theme: LuxTheme) -> None:
    assert theme.terminal.background == theme.palette.frame.bytes


@pytest.mark.parametrize("theme", LuxTheme.offered(), ids=lambda t: t.name)
@pytest.mark.parametrize("surface", ["frame", "floating"])
def test_a_control_edge_stands_off_what_it_is_drawn_on(
    theme: LuxTheme, surface: str
) -> None:
    under = getattr(theme.palette, surface).bytes

    assert _contrast(theme.palette.control.bytes, under) >= 3.0


@pytest.mark.parametrize("theme", LuxTheme.offered(), ids=lambda t: t.name)
def test_the_slider_number_reads_on_its_grab(theme: LuxTheme) -> None:
    assert _contrast(theme.palette.text.bytes, theme.palette.control.bytes) >= 3.0
