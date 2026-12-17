"""The size a new terminal frame opens at: 132 columns by 40 rows."""

from __future__ import annotations

from typing import Any, ClassVar, final

from imgui_bundle import ImVec2

from punt_lux.display.terminal.font import TerminalFont
from punt_lux.display.terminal.painter import CellGrid

__all__ = ["TerminalFrameSize"]


@final
class TerminalFrameSize:
    """A frame wide and tall enough for a 132 by 40 terminal, chrome included.

    Measured from the terminal font's own cell, so the grid the terminal then
    fits into the frame comes out at 132 by 40. It is only where a frame starts:
    the user resizes it from there.
    """

    COLS: ClassVar[int] = 132
    ROWS: ClassVar[int] = 40

    __slots__ = ()

    @classmethod
    def measure(cls, imgui: Any) -> tuple[float, float]:
        """Return the frame's ``(width, height)`` in pixels for the current style.

        Args:
            imgui: The ImGui module, or its scripted stand-in.
        """
        font = TerminalFont.font
        if font is not None:
            imgui.push_font(font, TerminalFont.size)
        try:
            cell = CellGrid.for_current_font(ImVec2(0.0, 0.0))
        finally:
            if font is not None:
                imgui.pop_font()
        padding = imgui.get_style().window_padding
        return (
            cls.COLS * cell.cell_w + 2.0 * padding.x,
            cls.ROWS * cell.cell_h + imgui.get_frame_height() + 2.0 * padding.y,
        )
