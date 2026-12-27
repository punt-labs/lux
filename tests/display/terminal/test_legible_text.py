"""Text a program colours is readable on what it is drawn on, in both themes."""

from __future__ import annotations

import colorsys

import pytest

from punt_lux.display.terminal.legible_text import LegibleText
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


_PALE = [
    ("38;2;255;255;135", (255, 255, 135)),
    ("38;5;228", (255, 255, 135)),
    ("38;2;175;215;255", (175, 215, 255)),
    ("38;5;153", (175, 215, 255)),
]
_PALE_IDS = ["yellow-24", "yellow-256", "blue-24", "blue-256"]


def _hue(colour: RGB) -> float:
    return colorsys.rgb_to_hsv(*(c / 255 for c in colour))[0]


@pytest.mark.parametrize(("sgr", "asked"), _PALE, ids=_PALE_IDS)
def test_a_pale_colour_on_white_is_darkened_in_its_own_hue(
    sgr: str, asked: RGB
) -> None:
    text, background = _painted(LuxTheme.light(), sgr)

    assert _contrast(text, background) >= 4.5
    assert _contrast(text, background) < 5.0  # only as far as needed
    assert _hue(text) == pytest.approx(_hue(asked), abs=0.02)


@pytest.mark.parametrize(("sgr", "asked"), _PALE, ids=_PALE_IDS)
def test_a_pale_colour_on_black_is_left_alone(sgr: str, asked: RGB) -> None:
    assert _painted(LuxTheme.dark(), sgr)[0] == asked


def test_a_mid_grey_stays_lighter_than_body_text() -> None:
    grey, _ = _painted(LuxTheme.light(), "38;2;160;160;160")
    body, _ = _painted(LuxTheme.light(), "39")

    assert _luminance(grey) > _luminance(body)


@pytest.mark.parametrize("theme", LuxTheme.offered(), ids=lambda t: t.name)
def test_every_256_colour_reads_on_the_background(theme: LuxTheme) -> None:
    unreadable = [
        index
        for index in range(256)
        if _contrast(*_painted(theme, f"38;5;{index}")) < 4.5
    ]

    assert unreadable == []


@pytest.mark.parametrize("theme", LuxTheme.offered(), ids=lambda t: t.name)
def test_a_chosen_colour_reads_on_a_painted_background(theme: LuxTheme) -> None:
    for sgr in ("38;2;200;180;0;43", "38;5;208;43", "38;2;60;60;60;48;2;20;20;20"):
        assert _contrast(*_painted(theme, sgr)) >= 4.5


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


def test_a_black_background_is_dark_in_dark() -> None:
    _, background = _painted(LuxTheme.dark(), "40")

    assert max(background) <= 0x30


@pytest.mark.parametrize("sgr", ["47", "107"])
def test_a_white_background_is_light_in_light(sgr: str) -> None:
    _, background = _painted(LuxTheme.light(), sgr)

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
        (LuxTheme.light(), "\x1b]11;#102030\x07"),
        (LuxTheme.dark(), "\x1b]10;#202020\x07"),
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
    "glyph",
    ["\u2580", "\u2584", "\u259f", "\u2801", "\u28ff", "\ue0b0", "\ue0d7"],
    ids=ascii,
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


def test_a_cell_of_only_graphics_runs_no_contrast_search() -> None:
    view = TerminalView()
    view.wear(LuxTheme.light().terminal)
    view.state.update()
    LegibleText.colour_for.cache_clear()

    view.feed("\x1b[38;2;250;250;210;48;2;255;255;255m\u2580\u2584".encode())
    view.state.update()

    assert LegibleText.colour_for.cache_info().misses == 0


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
