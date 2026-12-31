"""Where a source listing opens: at the line it names, marked, once."""

from __future__ import annotations

from typing import TYPE_CHECKING, Final, Protocol, Self, final

import imgui_bundle
from imgui_bundle import imgui

from punt_lux.display.heading_arrival import HeadingArrival
from punt_lux.display.theme.worn_palette import WornPalette

if TYPE_CHECKING:
    from punt_lux.display.replica.widget_state import WidgetState
    from punt_lux.display.theme.palette import Palette

__all__ = ["LineArrival", "LineEditor", "MarkedEditor"]

# Thin enough to read the line through.
_WASH_ALPHA: Final = 70
# The editor paints a marked number's background, not the number. Leaving it
# clear keeps the number as readable as the rest.
_CLEAR: Final = 0


class LineEditor(Protocol):
    """What marking and showing a line asks of the code editor."""

    def get_line_count(self) -> int: ...

    def clear_markers(self) -> None: ...

    def add_marker(
        self,
        line: int,
        line_number_color: int,
        text_color: int,
        line_number_tooltip: str,
        text_tooltip: str,
    ) -> None: ...

    def scroll_to_line(
        self,
        line: int,
        alignment: imgui_bundle.imgui_color_text_edit.TextEditor.Scroll,
    ) -> None: ...


@final
class MarkedEditor[E: LineEditor]:
    """One code editor and the line marked in it, which live and end together."""

    _editor: E
    _owner: WidgetState  # the state of the scene it was made for
    _index: int  # counted from 0; -1: no line is marked
    # None: the marker is still to be put.
    _worn: Palette | None
    __slots__ = ("_editor", "_index", "_owner", "_worn")

    def __new__(cls, editor: E, owner: WidgetState) -> Self:
        self = super().__new__(cls)
        self._editor = editor
        self._owner = owner
        self._index = -1
        self._worn = None
        return self

    @property
    def editor(self) -> E:
        return self._editor

    def belongs_to(self, state: WidgetState) -> bool:
        """Report whether the window it was made for is still the one open."""
        return self._owner is state

    def mark(self, index: int) -> None:
        """Make the line at ``index``, counted from 0, the one marked line."""
        if index != self._index:
            self._index = index
            self._worn = None

    def clear(self) -> None:
        if self._index >= 0:
            self._index = -1
            self._editor.clear_markers()

    def wear(self, palette: Palette) -> None:
        """Put the marker in ``palette``'s amber, unless it already wears it."""
        if self._index < 0 or palette is self._worn:
            return
        band = imgui.IM_COL32(*palette.warning.bytes, _WASH_ALPHA)
        self._editor.clear_markers()
        self._editor.add_marker(self._index, _CLEAR, band, "", "")
        self._worn = palette


@final
class LineArrival:
    """Take an editor to the line asked for, then leave the reader to scroll."""

    _once: HeadingArrival
    _state: WidgetState
    __slots__ = ("_once", "_state")

    def __new__(cls, state: WidgetState, elem_id: str) -> Self:
        self = super().__new__(cls)
        # A line is asked for on the same terms as a document's heading, and one
        # element is never both a listing and a document.
        self._once = HeadingArrival(state, elem_id)
        self._state = state
        return self

    def apply[E: LineEditor](
        self, marked: MarkedEditor[E], line: int, text: str
    ) -> None:
        """Mark and show ``line`` of ``text`` if it is due; 0 asks for none.

        Ask once a painted frame. A line past the end is the last one. The mark
        stays until another line is asked for, or the file is opened without one.
        """
        if not line and self._state.is_asked_for_a_look:
            marked.clear()
        if self._once.is_due(str(line) if line else "", text):
            editor = marked.editor
            index = min(line, editor.get_line_count()) - 1
            marked.mark(index)
            text_editor = imgui_bundle.imgui_color_text_edit.TextEditor
            editor.scroll_to_line(index, text_editor.Scroll.align_middle)
        marked.wear(WornPalette.current())
