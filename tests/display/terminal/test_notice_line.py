"""The message over a terminal: where it lies, and what it leaves alone."""

from __future__ import annotations

from collections.abc import Iterator
from unittest.mock import Mock

import pytest

pytest.importorskip("imgui_bundle")

from imgui_bundle import ImVec2, imgui

from punt_lux.display.terminal.notice_line import NoticeLine
from punt_lux.display.terminal.overlay_row import OverlayRow
from punt_lux.display.terminal.selection import Selection
from punt_lux.display.terminal.viewport import Viewport
from punt_lux.wire.model.elements.terminal import TerminalElement
from tests.display.terminal.imgui_screen import Screen, numbered, shown


@pytest.fixture
def screen(monkeypatch: pytest.MonkeyPatch) -> Iterator[Screen]:
    with shown(monkeypatch) as opened:
        yield opened


def _painted(screen: Screen, words: str, inset: int = 0) -> OverlayRow:
    """Paint one frame with the message and return the row it took."""
    rows: list[OverlayRow] = []

    def overlay(state: object, grid: object) -> None:
        row = OverlayRow.place(state, grid, inset)  # type: ignore[arg-type]
        assert row is not None
        rows.append(row)
        NoticeLine(words).paint(state, grid, inset)  # type: ignore[arg-type]

    imgui.new_frame()
    imgui.set_next_window_pos(ImVec2(0, 0))
    imgui.set_next_window_size(ImVec2(700, 600))
    imgui.begin("terminal window")
    screen.view.render_in_child("terminal", ImVec2(0, 308), overlay)
    imgui.end()
    imgui.render()
    return rows[0]


def test_it_lies_at_the_bottom_while_the_cursor_is_higher(screen: Screen) -> None:
    row = _painted(screen, "That path is not there")
    assert not row.is_above


def test_it_lies_at_the_top_while_the_cursor_is_at_the_bottom(
    screen: Screen,
) -> None:
    screen.view.feed(numbered(0, 60))
    screen.frame()
    assert _painted(screen, "That path is not there").is_above


def test_a_paused_terminal_has_it_one_row_further_in(screen: Screen) -> None:
    edge = _painted(screen, "x")
    inner = _painted(screen, "x", inset=1)
    assert inner.bottom <= edge.top + 1


def test_a_paused_terminals_message_leaves_the_cursor_in_sight(
    screen: Screen,
) -> None:
    screen.view.feed(numbered(0, 60) + b"\x1b[A")  # one row above the last
    screen.frame()
    assert _painted(screen, "x", inset=1).is_above


def test_the_words_are_painted(screen: Screen) -> None:
    drawn: list[int] = []

    def overlay(state: object, grid: object) -> None:
        dl = imgui.get_window_draw_list()
        before = dl.vtx_buffer.size()
        NoticeLine("abc").over(lambda _s, _g: None, lambda: False)(
            state,  # type: ignore[arg-type]
            grid,  # type: ignore[arg-type]
        )
        drawn.append(dl.vtx_buffer.size() - before)

    imgui.new_frame()
    imgui.set_next_window_size(ImVec2(700, 600))
    imgui.begin("terminal window")
    screen.view.render_in_child("terminal", ImVec2(0, 308), overlay)
    imgui.end()
    imgui.render()
    # Two filled rectangles and three glyphs, four corners each.
    assert drawn[0] >= 20


def test_no_words_leave_the_overlay_as_it_was() -> None:
    beneath = Mock()
    assert NoticeLine("").over(beneath, lambda: False) is beneath


def test_it_moves_neither_the_scroll_nor_the_selection(screen: Screen) -> None:
    screen.view.feed(numbered(0, 60))
    screen.frame()
    screen.wheel(3)
    screen.drag(0, 4)
    term = screen.view.term
    before = (Viewport(term).top, Selection(term).text())
    assert before[1]
    _painted(screen, "That path is not there")
    _painted(screen, "")
    assert (Viewport(term).top, Selection(term).text()) == before


def test_a_key_typed_as_it_appears_is_still_sent(screen: Screen) -> None:
    sent: list[bytes] = []
    screen.view.on_input = sent.append
    screen.frame()
    imgui.get_io().add_input_characters_utf8("q")
    _painted(screen, "That path is not there")
    screen.frame()
    assert b"".join(sent) == b"q"


def test_an_agents_notice_is_one_printable_line_of_eighty() -> None:
    elem = TerminalElement(id="t", session="s")
    elem.say("a\n\tb\x1b[0m" + "c" * 200)
    assert elem.notice.startswith("a b[0m")
    assert len(elem.notice) == 80
    assert elem.notice.isprintable()


def test_the_notice_survives_the_wire() -> None:
    elem = TerminalElement(id="t", session="s")
    elem.say("words")
    assert TerminalElement.from_dict(elem.to_dict()).notice == "words"
    assert "notice" not in TerminalElement(id="t", session="s").to_dict()
