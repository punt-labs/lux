"""One row painted over a terminal's screen, clear of its cursor."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, final

from imgui_bundle import ImVec2, imgui

from punt_lux.display.terminal.painter import CellGrid, rgba

if TYPE_CHECKING:
    from punt_lux.display.terminal.render_state import RenderState
    from punt_lux.display.theme.palette import Rgba

__all__ = ["OverlayRow"]


@final
@dataclass(frozen=True, slots=True)
class OverlayRow:
    """Where one row lies over the screen, and the columns it has."""

    top: float
    bottom: float
    cols: range
    left: float
    right: float
    is_above: bool  # it lies above the screen it covers, so it is ruled below

    @classmethod
    def place(
        cls, screen: RenderState, grid: CellGrid, inset: int = 0
    ) -> Self | None:  # None: not one whole row is in sight
        """Return the last row in sight, or the first if the cursor is in the last.

        A frame can show only part of the terminal, so what is in sight is what
        the draw list does not clip. ``inset`` rows are left to another overlay
        between this one and the edge.
        """
        dl = imgui.get_window_draw_list()
        low, high = dl.get_clip_rect_min(), dl.get_clip_rect_max()
        cols, rows = grid.whole_cells(low, high)
        if len(rows) <= inset:
            return None
        last = rows[-1]
        # A row cut in two under the last whole one is covered as well.
        cut = grid.top_left(0, last + 1).y < high.y
        is_at_edge = screen.cursor.is_among(range(last, last + 1 + cut))
        is_above = screen.cursor.is_among(range(last - inset, last + 1 + cut))
        if is_above != is_at_edge:
            inset = 0  # the overlay at the edge stayed below, so this side is free
        row = rows[inset] if is_above else last - inset
        top = grid.on_pixel(0, row).y
        bottom = grid.on_pixel(0, row + 1).y
        if not inset:
            top, bottom = (low.y, bottom) if is_above else (top, high.y)
        return cls(top, bottom, cols, low.x, high.x, is_above)

    def ground(
        self, screen: RenderState, grid: CellGrid, rule: Rgba
    ) -> imgui.ImDrawList:
        """Cover the row and rule it on the side facing the screen."""
        dl = imgui.get_window_draw_list()
        weight = max(1, round(grid.cell_h / 15))
        edge = self.bottom - weight if self.is_above else self.top
        dl.add_rect_filled(
            ImVec2(self.left, self.top),
            ImVec2(self.right, self.bottom),
            rgba(screen.bg),
        )
        dl.add_rect_filled(
            ImVec2(self.left, edge),
            ImVec2(self.right, edge + weight),
            rgba(rule.bytes),
        )
        return dl

    def text_top(self, grid: CellGrid) -> float:
        """Return where a line of text starts to sit in the middle of the row."""
        top = (self.top + self.bottom - grid.cell_h) / 2
        return round(top * grid.pixel_scale) / grid.pixel_scale
