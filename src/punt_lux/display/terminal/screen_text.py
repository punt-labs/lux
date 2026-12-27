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

    def __new__(
        cls, selection: Selection, viewport: Viewport, clipboard: ClipboardActions
    ) -> Self:
        self = super().__new__(cls)
        self._selection, self._viewport = selection, viewport
        self._clipboard = clipboard
        self._pressed = (0, 0)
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
        self._viewport.scroll_by(rows)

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

    def follow_mouse(
        self, grid: CellGrid, size: tuple[int, int], *, hovered: bool
    ) -> None:
        """Apply this frame's left button to the selection."""
        left = imgui.MouseButton_.left
        mouse = imgui.get_mouse_pos()
        col, row = grid.cell_at(mouse.x, mouse.y, *size)
        if hovered and imgui.is_mouse_clicked(left):
            self._press(imgui.get_mouse_clicked_count(left), (col, row))
        elif self._selection.dragging and imgui.is_mouse_down(left):
            # Dragging past an edge scrolls: -1 above the grid, 1 below it.
            edge = (mouse.y > grid.origin.y + size[1] * grid.cell_h) - (
                mouse.y < grid.origin.y
            )
            if edge:
                self.scroll_by(edge)
            self._selection.extend_drag(
                (col, row + self._viewport.top),
                has_moved=bool(edge) or (col, row) != self._pressed,
            )
        if imgui.is_mouse_released(left) and self._selection.end_drag():
            self._clipboard.copy_selection()

    def _press(self, clicks: int, at: tuple[int, int]) -> None:
        col, row = at
        if clicks == 1:
            self._pressed = at
            self._selection.start_drag((col, row + self._viewport.top))
            return
        selection = self._selection
        unit = selection.select_line if clicks >= 3 else selection.select_word
        if unit(at):  # a word or a line is finished as soon as it is chosen
            self._clipboard.copy_selection()
