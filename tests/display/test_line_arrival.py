"""Which lines an editor is told to mark and scroll to, and when."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

import pytest

from punt_lux.display.line_arrival import LineArrival, MarkedEditor
from punt_lux.display.replica.table_states import TableStates
from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.display.theme.palette import Palette
from punt_lux.display.theme.worn_palette import WornPalette

if TYPE_CHECKING:
    import imgui_bundle


class _Editor:
    """Ten lines that record what they are told."""

    marked: list[int]
    puts: int
    scrolled: list[int]

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.marked, self.puts, self.scrolled = [], 0, []
        return self

    def get_line_count(self) -> int:
        return 10

    def clear_markers(self) -> None:
        self.marked.clear()

    def add_marker(
        self,
        line: int,
        line_number_color: int,
        text_color: int,
        line_number_tooltip: str,
        text_tooltip: str,
    ) -> None:
        self.marked.append(line)
        self.puts += 1

    def scroll_to_line(
        self, line: int, alignment: imgui_bundle.imgui_color_text_edit.TextEditor.Scroll
    ) -> None:
        self.scrolled.append(line)


class _Listing:
    """One fake editor, its mark, and the arrival that drives them."""

    editor: _Editor
    _state: WidgetState
    _marked: MarkedEditor[_Editor]

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.editor = _Editor()
        self._state = WidgetState(TableStates())
        self._marked = MarkedEditor(self.editor, self._state)
        return self

    @property
    def state(self) -> WidgetState:
        return self._state

    def frames(self, line: int, count: int = 8) -> None:
        for _ in range(count):
            LineArrival(self._state, "src").apply(self._marked, line, "text")


@pytest.mark.parametrize(
    ("line", "index"), [(1, 0), (4, 3), (10, 9), (500, 9)], ids=str
)
def test_the_line_is_marked_and_a_line_past_the_end_is_the_last(
    line: int, index: int
) -> None:
    listing = _Listing()

    listing.frames(line)

    assert listing.editor.marked == [index]
    assert set(listing.editor.scrolled) == {index}


def test_the_editor_is_let_be_after_a_few_frames() -> None:
    listing = _Listing()
    listing.frames(4)
    listing.editor.scrolled.clear()

    listing.frames(4)

    assert listing.editor.scrolled == []


def test_no_line_leaves_the_mark_and_a_later_ask_returns() -> None:
    listing = _Listing()
    listing.frames(4)
    listing.editor.scrolled.clear()

    listing.frames(0)
    assert (listing.editor.marked, listing.editor.scrolled) == ([3], [])

    listing.frames(4)
    assert listing.editor.scrolled


def test_a_look_asked_without_a_line_clears_the_mark() -> None:
    listing = _Listing()
    listing.frames(4)

    listing.state.forget_arrivals()
    listing.frames(0)

    assert listing.editor.marked == []


def test_the_next_push_ends_the_look() -> None:
    listing = _Listing()
    listing.frames(4)
    listing.state.forget_arrivals()

    listing.state.reset_session_slots()
    listing.frames(0)

    assert listing.editor.marked == [3]


def test_the_marker_is_put_once_until_the_theme_changes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(WornPalette, "_palette", Palette.dark())
    listing = _Listing()
    listing.frames(4)
    puts = listing.editor.puts

    monkeypatch.setattr(WornPalette, "_palette", Palette.light())
    listing.frames(4)

    assert (puts, listing.editor.puts) == (1, 2)
