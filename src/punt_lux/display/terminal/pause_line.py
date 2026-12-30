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
        """Paint over the last row in sight, or the first if the cursor is there.

        A frame can show only part of the terminal, so what is in sight is what
        the draw list does not clip.
        """
        dl = imgui.get_window_draw_list()
        low, high = dl.get_clip_rect_min(), dl.get_clip_rect_max()
        cols, rows = grid.whole_cells(low, high)
        if not rows:
            return
        last = rows[-1]
        # A row cut in two under the last whole one is covered as well.
        cut = grid.top_left(0, last + 1).y < high.y
        weight = max(1, round(grid.cell_h / 15))
        if screen.cursor.is_among(range(last, last + 1 + cut)):
            top, bottom = low.y, grid.on_pixel(0, rows[0] + 1).y
            edge = bottom - weight  # the rule is on the side facing the screen
        else:
            top, bottom = grid.on_pixel(0, last).y, high.y
            edge = top
        dl.add_rect_filled(ImVec2(low.x, top), ImVec2(high.x, bottom), rgba(screen.bg))
        dl.add_rect_filled(
            ImVec2(low.x, edge), ImVec2(high.x, edge + weight), rgba(self.rule.bytes)
        )
        self._write(dl, grid, (top + bottom - grid.cell_h) / 2, cols)

    def _write(
        self, dl: imgui.ImDrawList, grid: CellGrid, top: float, cols: range
    ) -> None:
        state, shortcut = self._wording(len(cols))
        y = round(top * grid.pixel_scale) / grid.pixel_scale
        if state:
            at = ImVec2(grid.top_left(cols.start, 0).x, y)
            dl.add_text(at, rgba(self.state.bytes), state)
        left = max(cols.start, cols.stop - len(shortcut))
        at = ImVec2(grid.top_left(left, 0).x, y)
        dl.add_text(at, rgba(self.shortcut.bytes), shortcut)

    @classmethod
    def _wording(cls, cols: int) -> tuple[str, str]:
        """Return the fullest wording that fits in ``cols``, or else the shortest."""
        for state, shortcut in cls._WORDINGS:
            needed = len(shortcut) + (len(state) + cls._GAP if state else 0)
            if needed <= cols:
                return state, shortcut
        return cls._WORDINGS[-1]
