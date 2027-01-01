"""The few words a terminal shows over its screen about a click that failed."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from imgui_bundle import ImVec2

from punt_lux.display.terminal.overlay_row import OverlayRow
from punt_lux.display.terminal.painter import rgba
from punt_lux.display.theme.worn_palette import WornPalette

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.terminal.painter import CellGrid
    from punt_lux.display.terminal.render_state import RenderState
    from punt_lux.display.terminal.view import Overlay

__all__ = ["NoticeLine"]


@final
@dataclass(frozen=True, slots=True)
class NoticeLine:
    """One message, or none when it is empty."""

    words: str = ""

    def over(self, beneath: Overlay, is_paused: Callable[[], bool]) -> Overlay:
        """Return an overlay painting ``beneath`` and then this message.

        A paused terminal's own line keeps the edge, so this one sits one row in.
        """
        if not self.words:
            return beneath

        def _paint(screen: RenderState, grid: CellGrid) -> None:
            beneath(screen, grid)
            self.paint(screen, grid, int(is_paused()))

        return _paint

    def paint(self, screen: RenderState, grid: CellGrid, inset: int = 0) -> None:
        """Paint the words on one row, cut to the columns in sight."""
        row = OverlayRow.place(screen, grid, inset)
        if row is None:
            return
        palette = WornPalette.current()
        dl = row.ground(screen, grid, palette.warning)
        at = ImVec2(grid.top_left(row.cols.start, 0).x, row.text_top(grid))
        dl.add_text(at, rgba(palette.text.bytes), self.words[: len(row.cols)])
