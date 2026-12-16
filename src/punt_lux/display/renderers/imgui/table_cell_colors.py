"""CellColors — a table style's colours, parsed once, looked up per cell."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.renderers.imgui.table_cell_fill import (
    CellFill,
    RgbaFill,
    ThemeFill,
)
from punt_lux.display.renderers.imgui.table_text_color import (
    RgbaText,
    TextColor,
    ThemeText,
)

if TYPE_CHECKING:
    from punt_lux.wire.model.elements.table_style import CellStyle, TableStyle

__all__ = ["CellColors", "CellLook"]

_THEME_TEXT = ThemeText()
_THEME_FILL = ThemeFill()


@dataclass(frozen=True, slots=True)
class CellLook:
    """What one cell paints with: its text colour and its background."""

    text: TextColor
    fill: CellFill

    @property
    def is_plain(self) -> bool:
        """Report whether the cell is painted with the theme's own text and fill."""
        return self.text == _THEME_TEXT and self.fill == _THEME_FILL


@final
class CellColors:
    """Resolve a cell's text colour and background from a ``TableStyle``.

    Every colour is parsed when the object is built, so a frame's worth of
    lookups is dictionary access, and an unstyled table parses nothing.
    """

    _columns: tuple[TextColor, ...]
    _cells: dict[tuple[str, int], CellLook]
    __slots__ = ("_cells", "_columns")

    def __new__(cls, style: TableStyle) -> Self:
        self = super().__new__(cls)
        self._columns = tuple(RgbaText.from_hex(color) for color in style.column_colors)
        self._cells = {
            key: self._resolve(cell) for key, cell in style.cell_lookup().items()
        }
        return self

    @staticmethod
    @lru_cache(maxsize=64)
    def of_style(style: TableStyle) -> CellColors:
        """Return the resolution of ``style``, shared by every frame that paints it."""
        return CellColors(style)

    def of(self, row_id: str, column: int) -> CellLook:
        """Return how the cell at (``row_id``, ``column``) is painted.

        A cell's own text colour wins over its column's.
        """
        return self._cells.get((row_id, column)) or CellLook(
            self._column(column), _THEME_FILL
        )

    def _resolve(self, cell: CellStyle) -> CellLook:
        """Return the cell's text colour (else its column's) and its background."""
        own = RgbaText.from_hex(cell.color)
        text = self._column(cell.column) if own == _THEME_TEXT else own
        return CellLook(text, RgbaFill.from_hex(cell.bg))

    def _column(self, column: int) -> TextColor:
        """Return ``column``'s text colour; the theme's past the styled columns."""
        return self._columns[column] if column < len(self._columns) else _THEME_TEXT
