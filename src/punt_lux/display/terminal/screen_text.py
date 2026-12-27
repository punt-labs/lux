"""What the user does with text already on a terminal's screen."""

from __future__ import annotations

from typing import Self, final

from imgui_bundle import imgui

from punt_lux.display.terminal.clipboard import ClipboardActions
from punt_lux.display.terminal.painter import CellGrid
from punt_lux.display.terminal.selection import Selection
from punt_lux.display.terminal.viewport import Viewport

__all__ = ["ScreenText"]


@final
class ScreenText:
    """Scroll, select and copy one terminal's text, and go back to live output.

    ``Input`` is the other half: what goes to the program.
    """

    _selection: Selection
    _viewport: Viewport
    _clipboard: ClipboardActions
    _pressed: tuple[int, int]  # the viewport cell the current drag began on
    _pointer: tuple[int, int]  # the viewport cell it was last seen over
    _seen: int  # the last frame an open drag was drawn

    def __new__(
        cls, selection: Selection, viewport: Viewport, clipboard: ClipboardActions
    ) -> Self:
        self = super().__new__(cls)
        self._selection, self._viewport = selection, viewport
        self._clipboard = clipboard
        self._pressed = self._pointer = (0, 0)
        self._seen = 0
        return self

    @property
    def dragging(self) -> bool:
        return self._selection.dragging

    @property
    def selected(self) -> str:
        """The highlighted text, or an empty string."""
        return self._selection.text()

    @property
    def on_alternate_screen(self) -> bool:
        return self._viewport.on_alternate_screen

    def scroll_by(self, rows: int) -> None:
        """Scroll for the user; an open drag has moved if the view did."""
        top = self._viewport.top
        self._viewport.scroll_by(rows)
        if self._viewport.top != top:
            self._extend(has_moved=True)

    def typed(self) -> None:
        """Typing drops the highlight and returns to the live screen."""
        self._selection.clear()
        self._viewport.follow_output()

    def take_chord(self, page: int) -> bool:
        """Act on a copy, paste or page chord; true if one was pressed."""
        if self._clipboard.handle():
            return True
        if not imgui.get_io().key_shift:
            return False
        if imgui.is_key_pressed(imgui.Key.page_up):
            self.scroll_by(-page // 2)
        elif imgui.is_key_pressed(imgui.Key.page_down):
            self.scroll_by(page // 2)
        else:
            return False
        return True

    def end_missed_drag(self) -> None:
        """End a drag whose release will not be seen, copying it if it moved.

        Call once on every frame the terminal is drawn, before input. A release
        seen on time is left to ``follow_mouse``, which knows where it happened.
        Otherwise the range last highlighted stands. After frames the terminal
        was not drawn, the user may have copied something else, so nothing is
        copied.
        """
        if not self._selection.dragging:
            return
        frame = imgui.get_frame_count()
        was_unseen = frame - self._seen > 1
        self._seen = frame
        left = imgui.MouseButton_.left
        # A fresh press also says the last drag's button came up.
        if imgui.is_mouse_down(left) and not imgui.is_mouse_clicked(left):
            return
        is_up_on_time = not (was_unseen or imgui.is_mouse_down(left))
        if not (is_up_on_time and imgui.is_mouse_released(left)):
            self._finish(copy=not was_unseen)

    def follow_mouse(
        self, grid: CellGrid, size: tuple[int, int], *, hovered: bool
    ) -> None:
        """Apply this frame's left button to the selection."""
        left = imgui.MouseButton_.left
        mouse = imgui.get_mouse_pos()
        at = grid.cell_at(mouse.x, mouse.y, *size)
        if hovered and imgui.is_mouse_clicked(left):
            self._press(imgui.get_mouse_clicked_count(left), at)
        elif not self._selection.dragging:
            return
        elif imgui.is_mouse_down(left):
            self._pointer = at
            # Dragging past an edge scrolls: -1 above the grid, 1 below it. A
            # press under the last row that stays put is not a drag.
            edge = (mouse.y > grid.origin.y + size[1] * grid.cell_h) - (
                mouse.y < grid.origin.y
            )
            if edge and imgui.is_mouse_dragging(left, 1.0):
                self.scroll_by(edge)
            self._extend(has_moved=at != self._pressed)
        elif imgui.is_mouse_released(left):
            self._pointer = at
            self._extend(has_moved=at != self._pressed)
            self._finish(copy=True)

    def _finish(self, *, copy: bool) -> None:
        if self._selection.end_drag() and copy:
            self._clipboard.copy_selection()

    def _extend(self, *, has_moved: bool) -> None:
        col, row = self._pointer
        self._selection.extend_drag(
            (col, row + self._viewport.top), has_moved=has_moved
        )

    def _press(self, clicks: int, at: tuple[int, int]) -> None:
        col, row = at
        if clicks == 1:
            self._pressed = self._pointer = at
            self._seen = imgui.get_frame_count()
            self._selection.start_drag((col, row + self._viewport.top))
            return
        selection = self._selection
        unit = selection.select_line if clicks >= 3 else selection.select_word
        if unit(at):  # a word or a line is finished as soon as it is chosen
            self._clipboard.copy_selection()
