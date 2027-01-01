"""The line a paused terminal shows over its own screen."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar, Self, final

from imgui_bundle import ImVec2, imgui

from punt_lux.display.terminal.overlay_row import OverlayRow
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
        """Paint over the last row in sight, or the first if the cursor is there."""
        row = OverlayRow.place(screen, grid)
        if row is None:
            return
        dl = row.ground(screen, grid, self.rule)
        self._write(dl, grid, row.text_top(grid), row.cols)

    def _write(
        self, dl: imgui.ImDrawList, grid: CellGrid, y: float, cols: range
    ) -> None:
        state, shortcut = self._wording(len(cols))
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
