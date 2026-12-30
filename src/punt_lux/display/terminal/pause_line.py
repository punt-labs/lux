"""The line a paused terminal shows over its own screen."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar, Self, final

from imgui_bundle import ImVec2, imgui

from punt_lux.display.terminal.painter import CellGrid, rgba

if TYPE_CHECKING:
    from punt_lux.display.terminal.render_state import RenderState
    from punt_lux.display.theme.palette import Palette, Rgba

__all__ = ["PauseLine"]


@final
@dataclass(frozen=True, slots=True)
class PauseLine:
    """One row that says typing is paused and which keys resume it, in its colours.

    It is painted over the screen, so the program keeps its rows and columns.
    """

    _STATE: ClassVar[str] = "Typing paused"
    _CHORD: ClassVar[str] = "Ctrl+Shift+Space"
    _GAP: ClassVar[int] = 2  # least cells between the two parts
    # What is said on the left and on the right, the fullest first.
    _WORDINGS: ClassVar[tuple[tuple[str, str], ...]] = (
        (_STATE, f"{_CHORD} to resume"),
        (_STATE, _CHORD),
        ("", f"{_CHORD} to resume"),
        ("", _CHORD),
    )

    rule: Rgba
    state: Rgba
    shortcut: Rgba

    @classmethod
    def at_rest(cls, palette: Palette) -> Self:
        """Return the line as it looks until something is typed."""
        return cls(palette.hairline, palette.warning, palette.dim)

    @classmethod
    def after_typing(cls, palette: Palette) -> Self:
        """Return the line as it looks once a key has been dropped."""
        return cls(palette.warning, palette.warning, palette.text)

    def paint(self, screen: RenderState, grid: CellGrid) -> None:
        """Paint over the last row in view, or the first if the cursor is there."""
        low, size = imgui.get_window_pos(), imgui.get_window_size()
        right, bottom = low.x + size.x, low.y + size.y
        last = max(0, int((bottom - grid.origin.y) / grid.cell_h) - 1)
        at_top = screen.cursor.is_on_row(last)
        row = 0 if at_top else last
        top, under = grid.on_pixel(0, row).y, grid.on_pixel(0, row + 1).y
        dl = imgui.get_window_draw_list()
        end = under if at_top else bottom
        dl.add_rect_filled(ImVec2(low.x, top), ImVec2(right, end), rgba(screen.bg))
        weight = max(1, round(grid.cell_h / 15))
        edge = under - weight if at_top else top  # the side facing the screen
        dl.add_rect_filled(
            ImVec2(low.x, edge), ImVec2(right, edge + weight), rgba(self.rule.bytes)
        )
        # Part of a row can be left over under the last one: use it as margin.
        margin = max(0.0, (end - top - grid.cell_h) / 2)
        self._write(dl, grid, top + margin, int(size.x / grid.cell_w))

    def _write(
        self, dl: imgui.ImDrawList, grid: CellGrid, top: float, cols: int
    ) -> None:
        state, shortcut = self._wording(cols)
        y = round(top * grid.pixel_scale) / grid.pixel_scale
        if state:
            at = ImVec2(grid.top_left(0, 0).x, y)
            dl.add_text(at, rgba(self.state.bytes), state)
        at = ImVec2(grid.top_left(max(0, cols - len(shortcut)), 0).x, y)
        dl.add_text(at, rgba(self.shortcut.bytes), shortcut)

    @classmethod
    def _wording(cls, cols: int) -> tuple[str, str]:
        """Return the fullest wording that fits in ``cols``, or else the shortest."""
        for state, shortcut in cls._WORDINGS:
            needed = len(shortcut) + (len(state) + cls._GAP if state else 0)
            if needed <= cols:
                return state, shortcut
        return cls._WORDINGS[-1]
