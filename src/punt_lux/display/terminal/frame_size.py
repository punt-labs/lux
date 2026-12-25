"""The size a new terminal frame opens at: 132 columns by 40 rows."""

from __future__ import annotations

from typing import Any, ClassVar, final

from imgui_bundle import ImVec2

from punt_lux.display.terminal.font import TerminalFont
from punt_lux.display.terminal.painter import CellGrid
from punt_lux.display.theme.float_border import FloatBorder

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
    def measure(cls, imgui: Any, *, has_tabs: bool = False) -> tuple[float, float]:
        """Return the floating frame's ``(width, height)`` in pixels.

        Args:
            imgui: The ImGui module, or its scripted stand-in.
            has_tabs: Whether the frame shows a tab bar above the terminal.
        """
        cell = cls._cell(imgui)
        pad_x, _ = FloatBorder.content_pad()
        return (
            cls.COLS * cell.cell_w + 2.0 * pad_x,
            cls.ROWS * cell.cell_h + cls._chrome(imgui, has_tabs=has_tabs),
        )

    @staticmethod
    def _cell(imgui: Any) -> CellGrid:
        """Measure one cell of the terminal font."""
        font = TerminalFont.font
        if font is not None:
            imgui.push_font(font, TerminalFont.size)
        try:
            return CellGrid.for_current_font(ImVec2(0.0, 0.0))
        finally:
            if font is not None:
                imgui.pop_font()

    @staticmethod
    def _chrome(imgui: Any, *, has_tabs: bool) -> float:
        """Return the height a floating frame adds around its terminal rows."""
        _, pad_y = FloatBorder.content_pad()
        chrome = FloatBorder.title_band() + 2.0 * pad_y
        if has_tabs:
            spacing = imgui.get_style().item_spacing.y
            chrome += float(imgui.get_frame_height()) + spacing
        return chrome
