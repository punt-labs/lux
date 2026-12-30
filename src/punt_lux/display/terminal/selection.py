"""Text selection, owned by Ghostty.

Ghostty stores the selection as tracked references into the screen, so it
stays on the right text while output scrolls, and it formats the selected
text (soft-wrapped lines joined, trailing spaces trimmed). The widget only
turns mouse gestures into selection calls; it doesn't track a range itself.
"""

from __future__ import annotations

from typing import Literal, Self

from punt_lux.display.terminal.viewport import Viewport
from punt_lux.terminal.ffi import Terminal, ffi, handle, init_sized, lib

__all__ = ["Selection"]

Cell = tuple[int, int]  # (column, row)


class Selection:
    """Drag, word and line selection for one terminal."""

    _term: Terminal
    _viewport: Viewport
    _anchor: Cell | None  # None outside a drag
    _has_left: bool  # whether this drag has been outside its first cell

    def __new__(cls, term: Terminal) -> Self:
        self = super().__new__(cls)
        self._term = term
        self._viewport = Viewport(term)
        self._anchor = None  # screen coordinates: survive scrolling
        self._has_left = False
        return self

    @property
    def dragging(self) -> bool:
        return self._anchor is not None

    def start_drag(self, at_screen: Cell) -> None:
        """Begin a drag at a screen cell; clears any existing selection."""
        self._anchor = at_screen
        self._has_left = False
        self.clear()

    def extend_drag(self, to_screen: Cell, *, has_moved: bool) -> None:
        """Drag to a cell; ``has_moved`` says the pointer or the view has moved.

        Output scrolling under a still pointer changes ``to_screen`` but is no drag.
        """
        if self._anchor is None:
            return
        self._has_left = self._has_left or has_moved
        if self._has_left:  # back at the start, the selection is that one cell
            start, end = map(self._viewport.nearest, (self._anchor, to_screen))
            self._set(start, end, "screen")

    def end_drag(self) -> bool:
        """End any drag; true if it selected something."""
        has_selected = self._anchor is not None and self._has_left
        self._anchor = None
        return has_selected

    def select_word(self, at_viewport: Cell) -> bool:
        """Select the word there; false if there is none."""
        return self._select_unit("Word", at_viewport)

    def select_line(self, at_viewport: Cell) -> bool:
        """Select the line there; false if there is none."""
        return self._select_unit("Line", at_viewport)

    def clear(self) -> None:
        lib.ghostty_terminal_set(
            handle(self._term), lib.GHOSTTY_TERMINAL_OPT_SELECTION, ffi.NULL
        )

    def text(self) -> str:
        """Return selected text with soft wraps joined, or an empty string."""
        sel = init_sized("GhosttySelection")
        if lib.ghostty_terminal_get(
            handle(self._term), lib.GHOSTTY_TERMINAL_DATA_SELECTION, sel
        ):
            return ""
        text: str = self._term.formatted_selection(sel)
        return text

    def _set(self, start: Cell, end: Cell, coords: str) -> None:
        sel = init_sized("GhosttySelection")
        sel.start = self._term.ref(*start, coords)[0]
        sel.end = self._term.ref(*end, coords)[0]
        lib.ghostty_terminal_set(
            handle(self._term), lib.GHOSTTY_TERMINAL_OPT_SELECTION, sel
        )

    def _select_unit(self, kind: Literal["Word", "Line"], at: Cell) -> bool:
        if not self._viewport.holds(at):
            return False
        sel = init_sized("GhosttySelection")
        ref = self._term.ref(*at, "viewport")[0]
        if kind == "Word":
            word = init_sized("GhosttyTerminalSelectWordOptions")
            word.ref = ref
            result = lib.ghostty_terminal_select_word(handle(self._term), word, sel)
        else:
            line = init_sized("GhosttyTerminalSelectLineOptions")
            line.ref = ref
            result = lib.ghostty_terminal_select_line(handle(self._term), line, sel)
        if result == 0:
            lib.ghostty_terminal_set(
                handle(self._term), lib.GHOSTTY_TERMINAL_OPT_SELECTION, sel
            )
        return bool(result == 0)
