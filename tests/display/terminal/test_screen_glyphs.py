"""Reading the unbroken text around one character of a screen."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from punt_lux.display.terminal.screen_glyphs import ScreenGlyphs, UnbrokenText
from punt_lux.display.terminal.view import TerminalView


@pytest.fixture
def view() -> Iterator[TerminalView]:
    terminal = TerminalView(10, 6)
    yield terminal
    terminal.close()


@pytest.mark.parametrize(
    ("line", "cell", "expected"),
    [
        ("see src/a.py now", (6, 0), UnbrokenText("src/a.py", 2, " ", " ")),
        ("src/app.py:12", (1, 1), UnbrokenText("src/app.py:12", 11, "", "")),
        ('"a.py"', (1, 0), UnbrokenText("a.py", 0, '"', '"')),
        ("é/a.py", (2, 0), UnbrokenText("é/a.py", 2, "", "")),
    ],
)
def test_the_text_around_a_character(
    view: TerminalView,
    line: str,
    cell: tuple[int, int],
    expected: UnbrokenText,
) -> None:
    view.feed(line.encode())
    glyphs = ScreenGlyphs(view.term)
    assert glyphs.unbroken(glyphs.at(*cell), 100) == expected


def test_a_character_too_far_into_its_run_has_no_text(view: TerminalView) -> None:
    view.feed(b"abcdefgh")
    glyphs = ScreenGlyphs(view.term)
    assert glyphs.unbroken(glyphs.at(5, 0), 4) is None
