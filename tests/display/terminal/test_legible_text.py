"""Text on a named background a program sets is readable in both themes."""

from __future__ import annotations

import pytest

from punt_lux.display.terminal.model import RGB
from punt_lux.display.terminal.view import TerminalView
from punt_lux.display.theme.lux_theme import LuxTheme

NAMED_BACKGROUNDS = [*range(40, 48), *range(100, 108)]
NAMED_TEXT = [39, *range(30, 38), *range(90, 98)]


def _luminance(colour: RGB) -> float:
    linear = [
        c / 3294.6 if c <= 10 else (((c / 255) + 0.055) / 1.055) ** 2.4 for c in colour
    ]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast(one: RGB, other: RGB) -> float:
    high, low = sorted((_luminance(one), _luminance(other)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def _painted(theme: LuxTheme, sgr: str) -> tuple[RGB, RGB]:
    """The text and background colours a cell written with ``sgr`` is drawn in."""
    view = TerminalView()
    view.wear(theme.terminal)
    view.feed(f"\x1b[{sgr}mx".encode())
    view.state.update()
    row = view.state.rows[0]
    return row.runs[0].fg, row.bgs[0].color if row.bgs else view.state.bg


@pytest.mark.parametrize("theme", LuxTheme.offered(), ids=lambda t: t.name)
def test_text_on_every_named_background_is_readable(theme: LuxTheme) -> None:
    unreadable = [
        f"{text};{background}"
        for background in NAMED_BACKGROUNDS
        for text in NAMED_TEXT
        for sgr in (f"{text};{background}", f"7;{text};{background}")
        if _contrast(*_painted(theme, sgr)) < 4.5
    ]

    assert unreadable == []


@pytest.mark.parametrize("theme", LuxTheme.offered(), ids=lambda t: t.name)
@pytest.mark.parametrize(
    ("sgr", "text"),
    [("38;2;200;180;0;43", (200, 180, 0)), ("38;5;208;43", (255, 135, 0))],
    ids=["24-bit", "256"],
)
def test_text_in_a_colour_the_program_chose_is_left_alone(
    theme: LuxTheme, sgr: str, text: RGB
) -> None:
    assert _painted(theme, sgr)[0] == text


@pytest.mark.parametrize("theme", LuxTheme.offered(), ids=lambda t: t.name)
def test_all_sixteen_colours_read_as_painted(theme: LuxTheme) -> None:
    unreadable = [
        sgr
        for text in NAMED_TEXT
        for sgr in (str(text), f"7;{text}")
        if _contrast(*_painted(theme, sgr)) < 4.5
    ]

    assert unreadable == []


@pytest.mark.parametrize("theme", LuxTheme.offered(), ids=lambda t: t.name)
def test_named_text_reads_on_a_24_bit_background(theme: LuxTheme) -> None:
    for sgr in ("39;48;2;20;20;20", "39;48;2;240;240;240", "33;48;2;200;180;0"):
        assert _contrast(*_painted(theme, sgr)) >= 4.5


def test_a_black_background_is_dark_in_black_is_black() -> None:
    _, background = _painted(LuxTheme.black_is_black(), "40")

    assert max(background) <= 0x30


@pytest.mark.parametrize("sgr", ["47", "107"])
def test_a_white_background_is_light_in_white_is_white(sgr: str) -> None:
    _, background = _painted(LuxTheme.white_is_white(), sgr)

    assert min(background) >= 0xC0


@pytest.mark.parametrize("theme", LuxTheme.offered(), ids=lambda t: t.name)
def test_black_on_white_and_white_on_black_keep_their_sense(theme: LuxTheme) -> None:
    text, background = _painted(theme, "30;47")
    assert _luminance(text) < _luminance(background)

    text, background = _painted(theme, "37;40")
    assert _luminance(text) > _luminance(background)


@pytest.mark.parametrize("theme", LuxTheme.offered(), ids=lambda t: t.name)
def test_readable_text_keeps_the_colour_the_program_asked_for(theme: LuxTheme) -> None:
    on_theme = [_painted(theme, str(30 + i))[0] for i in range(1, 7)]

    assert on_theme == list(theme.terminal.ansi[1:7])


@pytest.mark.parametrize(
    ("theme", "own"),
    [
        (LuxTheme.white_is_white(), "\x1b]11;#102030\x07"),
        (LuxTheme.black_is_black(), "\x1b]10;#202020\x07"),
    ],
    ids=["own background", "own text"],
)
def test_plain_text_is_corrected_like_styled_text(theme: LuxTheme, own: str) -> None:
    view = TerminalView()
    view.wear(theme.terminal)
    view.feed(f"{own}plain\r\nplain \x1b[1mbold".encode())
    view.state.update()

    runs = [run for row in view.state.rows for run in row.runs]

    assert [r.text for r in runs if _contrast(r.fg, view.state.bg) < 4.5] == []


@pytest.mark.parametrize("theme", LuxTheme.offered(), ids=lambda t: t.name)
@pytest.mark.parametrize(
    "glyph", ["\u2580", "\u2584", "\u259f", "\ue0b0", "\ue0d7"], ids=ascii
)
def test_block_graphics_keep_their_colour(theme: LuxTheme, glyph: str) -> None:
    view = TerminalView()
    view.wear(theme.terminal)
    view.feed(f"\x1b[31;42mab{glyph}{glyph}cd".encode())
    view.state.update()

    runs = view.state.rows[0].runs
    drawn = {run.text: (run.x, run.fg) for run in runs}

    assert drawn[glyph * 2] == (2, theme.terminal.ansi[1])
    assert drawn["ab"][1] != theme.terminal.ansi[1]
    assert drawn["cd"] == (4, drawn["ab"][1])


@pytest.mark.parametrize("theme", LuxTheme.offered(), ids=lambda t: t.name)
def test_line_drawing_is_still_corrected(theme: LuxTheme) -> None:
    text, background = _painted_glyph(theme, "31;42", "\u2500")

    assert _contrast(text, background) >= 4.5


def _painted_glyph(theme: LuxTheme, sgr: str, glyph: str) -> tuple[RGB, RGB]:
    view = TerminalView()
    view.wear(theme.terminal)
    view.feed(f"\x1b[{sgr}m{glyph}".encode())
    view.state.update()
    return view.state.rows[0].runs[0].fg, view.state.rows[0].bgs[0].color
