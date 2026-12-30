"""Which web link, if any, is under one cell of a terminal's screen."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from punt_lux.display.terminal.screen_link import ScreenLink
from punt_lux.display.terminal.view import TerminalView

_URL = "https://example.com/a/b?c=1#d"
_COLS = 40


@pytest.fixture
def view() -> Iterator[TerminalView]:
    terminal = TerminalView(_COLS, 6)
    yield terminal
    terminal.close()


def _at(view: TerminalView, col: int, row: int = 0) -> ScreenLink | None:
    return ScreenLink.at(view.term, (col, row))


def _osc8(target: str, text: str) -> str:
    return f"\x1b]8;;{target}\x1b\\{text}\x1b]8;;\x1b\\"


def test_an_address_in_the_text_is_a_link_on_its_cells(view: TerminalView) -> None:
    view.feed(f"see {_URL} now".encode())
    link = _at(view, 10)
    assert link == ScreenLink(_URL, ((0, 4, 3 + len(_URL)),))


@pytest.mark.parametrize("col", [0, 3, 4 + len(_URL), 39])
def test_the_text_around_an_address_is_no_link(view: TerminalView, col: int) -> None:
    view.feed(f"see {_URL} now".encode())
    assert _at(view, col) is None


@pytest.mark.parametrize(
    ("text", "url"),
    [
        ("https://x.dev/a.", "https://x.dev/a"),
        ("https://x.dev/a, then", "https://x.dev/a"),
        ("https://x.dev/a?!", "https://x.dev/a"),
        ("(https://x.dev/a)", "https://x.dev/a"),
        ("[see https://x.dev/a].", "https://x.dev/a"),
        ("'https://x.dev/a'", "https://x.dev/a"),
        ('"https://x.dev/a"', "https://x.dev/a"),
        ("<https://x.dev/a>", "https://x.dev/a"),
        ("│https://x.dev/a│", "https://x.dev/a"),
        ("url=https://x.dev/a", "https://x.dev/a"),
        ("HTTP://x.dev/a", "http://x.dev/a"),
        ("https://x.dev/Lux_(software)", "https://x.dev/Lux_(software)"),
        ("(https://x.dev/Lux_(software)).", "https://x.dev/Lux_(software)"),
        ("https://x.dev/a[1]", "https://x.dev/a[1]"),
        ("**https://x.dev/a**", "https://x.dev/a"),
        ("\u201chttps://x.dev/a\u201d", "https://x.dev/a"),
        ("\u2018https://x.dev/a\u2019", "https://x.dev/a"),
        ("\u00abhttps://x.dev/a\u00bb", "https://x.dev/a"),
        ("|https://x.dev/a|", "https://x.dev/a"),
        ("|https://x.dev/a|next", "https://x.dev/a"),
        ("https://x.dev/a\u2026", "https://x.dev/a"),
        ("https://x.dev/a\u3002", "https://x.dev/a"),
        ("https://x.dev/a_", "https://x.dev/a_"),
        ("https://x.dev/a*b", "https://x.dev/a*b"),
        ("https://x.dev/it\u2019s", "https://x.dev/it\u2019s"),
    ],
)
def test_the_sentence_keeps_its_punctuation(
    view: TerminalView, text: str, url: str
) -> None:
    view.feed(text.encode())
    link = _at(view, text.lower().index("x.dev"))
    assert link is not None
    assert link.url == url


_MARKDOWN = "[https://x.dev/a](https://x.dev/a)"


@pytest.mark.parametrize(
    ("text", "col", "url", "first"),
    [
        (_MARKDOWN, 3, "https://x.dev/a", 1),
        (_MARKDOWN, 22, "https://x.dev/a", 18),
        ("(https://x.dev/a),then", 5, "https://x.dev/a", 1),
        ("[https://x.dev/a],[b]", 5, "https://x.dev/a", 1),
        ("{https://x.dev/a}{b}", 5, "https://x.dev/a", 1),
        ("(https://a.dev/1)(https://b.dev/2)", 25, "https://b.dev/2", 18),
        ("https://x.dev/w_(y)/z)more", 5, "https://x.dev/w_(y)/z", 0),
        ("https://x.dev/go/https://y.dev", 22, "https://x.dev/go/https://y.dev", 0),
    ],
)
def test_an_address_ends_at_a_bracket_it_did_not_open(
    view: TerminalView, text: str, col: int, url: str, first: int
) -> None:
    view.feed(text.encode())
    link = _at(view, col)
    assert link == ScreenLink(url, ((0, first, first + len(url) - 1),))


@pytest.mark.parametrize("col", [0, 16, 17, 33])
def test_what_stands_between_two_addresses_is_no_link(
    view: TerminalView, col: int
) -> None:
    view.feed(_MARKDOWN.encode())
    assert _at(view, col) is None


def test_a_trimmed_full_stop_is_not_part_of_the_link(view: TerminalView) -> None:
    view.feed(b"https://x.dev/a.")
    assert _at(view, 15) is None


@pytest.mark.parametrize(
    "text", ["ftp://x.dev/a", "file:///etc/hosts", "x.dev/a", "https://", "http:x"]
)
def test_other_text_is_no_link(view: TerminalView, text: str) -> None:
    view.feed(text.encode())
    assert _at(view, 2) is None


@pytest.mark.parametrize(
    ("text", "url"),
    [
        ("fetch('https://x.dev/a').then(x)", "https://x.dev/a"),
        ("url='https://x.dev/path',status=200", "https://x.dev/path"),
        ("a='https://x.dev/a_(b)'+c", "https://x.dev/a_(b)"),
        ("x='https://x.dev/a.'+c", "https://x.dev/a"),
        ("see https://x.dev/it's", "https://x.dev/it's"),
        ("see https://x.dev/a'b'c", "https://x.dev/a'b'c"),
    ],
)
def test_a_single_quoted_address_ends_at_its_closing_quote(
    view: TerminalView, text: str, url: str
) -> None:
    view.feed(text.encode())
    start = text.index("https")
    link = _at(view, start + 3)
    assert link == ScreenLink(url, ((0, start, start + len(url) - 1),))


@pytest.mark.parametrize("after", ["').then", "then", "(x)"])
def test_text_after_the_closing_quote_is_no_link(
    view: TerminalView, after: str
) -> None:
    text = "fetch('https://x.dev/a').then(x)"
    view.feed(text.encode())
    assert _at(view, text.index(after)) is None


_LONG = "https://example.com/" + "abcdefgh/" * 8  # 92 cells: three rows


def test_a_quoted_address_wrapped_over_rows_ends_at_its_quote(
    view: TerminalView,
) -> None:
    view.feed(f"f('{_LONG}',x)".encode())
    link = _at(view, 5, 1)
    last = len(f"f('{_LONG}") % _COLS - 1
    assert link == ScreenLink(_LONG, ((0, 3, 39), (1, 0, 39), (2, 0, last)))


@pytest.mark.parametrize("cell", [(30, 0), (5, 1), (3, 2)])
def test_an_address_wrapped_over_rows_is_one_link(
    view: TerminalView, cell: tuple[int, int]
) -> None:
    view.feed(f"at: {_LONG}".encode())
    link = _at(view, *cell)
    last = len(f"at: {_LONG}") % _COLS - 1
    assert link == ScreenLink(_LONG, ((0, 4, 39), (1, 0, 39), (2, 0, last)))


def test_a_line_break_ends_an_address(view: TerminalView) -> None:
    head = "https://example.com/" + "a" * 20  # exactly one row
    view.feed(f"{head}\r\nrest".encode())
    link = _at(view, 3)
    assert link == ScreenLink(head, ((0, 0, 39),))


def test_wide_characters_take_two_cells(view: TerminalView) -> None:
    view.feed("漢字 https://x.dev/道 end".encode())
    link = _at(view, 5)
    assert link == ScreenLink("https://x.dev/道", ((0, 5, 5 + 15),))


def test_the_second_cell_of_a_wide_character_is_the_link(view: TerminalView) -> None:
    view.feed("https://x.dev/道".encode())
    assert _at(view, 15) == _at(view, 0)


def test_a_wide_character_pushed_to_the_next_row_keeps_the_link(
    view: TerminalView,
) -> None:
    head = "https://example.com/" + "a" * 19  # one cell short of the row
    view.feed(f"{head}道b".encode())
    link = _at(view, 1, 1)
    assert link == ScreenLink(f"{head}道b", ((0, 0, 38), (1, 0, 2)))


def test_an_osc_8_web_link_opens_its_target(view: TerminalView) -> None:
    view.feed(f"go {_osc8(_URL, 'click here')} now".encode())
    assert _at(view, 7) == ScreenLink(_URL, ((0, 3, 12),))


def test_an_osc_8_link_wrapped_over_rows_is_one_link(view: TerminalView) -> None:
    view.feed(("x" * 35 + _osc8(_URL, "click here")).encode())
    assert _at(view, 2, 1) == ScreenLink(_URL, ((0, 35, 39), (1, 0, 4)))


@pytest.mark.parametrize("target", ["file:///etc/hosts", "mailto:a@x.dev"])
def test_an_osc_8_link_elsewhere_is_no_link_yet(
    view: TerminalView, target: str
) -> None:
    view.feed(_osc8(target, "https://x.dev/a").encode())
    assert _at(view, 3) is None


def test_an_address_stops_where_an_osc_8_link_starts(view: TerminalView) -> None:
    view.feed(f"https://x.dev/a{_osc8(_URL, 'next')}".encode())
    link = _at(view, 3)
    assert link == ScreenLink("https://x.dev/a", ((0, 0, 14),))


def test_an_address_in_scrollback_is_found_by_its_screen_row(
    view: TerminalView,
) -> None:
    view.feed(f"{_URL}\r\n".encode() + b"line\r\n" * 30)
    link = _at(view, 3, 0)
    assert link == ScreenLink(_URL, ((0, 0, len(_URL) - 1),))


@pytest.mark.parametrize("cell", [(0, 0), (39, 5)])
def test_a_blank_cell_is_no_link(view: TerminalView, cell: tuple[int, int]) -> None:
    assert _at(view, *cell) is None


@pytest.mark.parametrize(
    "text",
    [
        "https://x.dev/a\ufffdb",
        "https://x.dev/a" + "\u0301" * 40 + "b",  # more marks than a cell is read
        _osc8("https://x.dev/\ufffd", "https://x.dev/a"),
    ],
    ids=["written", "unheld-text", "replaced-target"],
)
def test_an_address_that_could_not_be_read_whole_is_no_link(
    view: TerminalView, text: str
) -> None:
    view.feed(text.encode())
    assert _at(view, 3) is None
