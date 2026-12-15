"""CellColors — a table style's colours, parsed once, looked up per cell."""

from __future__ import annotations

from functools import lru_cache
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.renderers._color import parse_hex_color

if TYPE_CHECKING:
    from punt_lux.wire.model.elements.table_style import CellStyle, TableStyle

__all__ = ["CellColors", "Rgba"]

type Rgba = tuple[float, float, float, float]
type Resolved = tuple[Rgba | None, Rgba | None]


@final
class CellColors:
    """Resolve a cell's text colour and background from a ``TableStyle``.

    Every colour is parsed when the object is built, so a frame's worth of
    lookups is dictionary access, and an unstyled table parses nothing.
    """

    _columns: tuple[Rgba | None, ...]
    _cells: dict[tuple[str, int], Resolved]
    __slots__ = ("_cells", "_columns")

    def __new__(cls, style: TableStyle) -> Self:
        self = super().__new__(cls)
        self._columns = tuple(self._parse(color) for color in style.column_colors)
        self._cells = {
            key: self._resolve(cell) for key, cell in style.cell_lookup().items()
        }
        return self

    @staticmethod
    @lru_cache(maxsize=64)
    def of_style(style: TableStyle) -> CellColors:
        """Return the resolution of ``style``, shared by every frame that paints it."""
        return CellColors(style)

    def of(self, row_id: str, column: int) -> Resolved:
        """Return ``(text colour, background)`` for the cell; ``None`` is the default.

        A cell's own text colour wins over its column's.
        """
        return self._cells.get((row_id, column)) or (self._column(column), None)

    def _resolve(self, cell: CellStyle) -> Resolved:
        """Return the cell's text colour (else its column's) and its background."""
        text = self._parse(cell.color) or self._column(cell.column)
        return (text, self._parse(cell.bg))

    def _column(self, column: int) -> Rgba | None:
        """Return ``column``'s text colour, or ``None`` for the theme default."""
        return self._columns[column] if column < len(self._columns) else None

    @staticmethod
    def _parse(hex_color: str) -> Rgba | None:
        """Return ``hex_color`` as RGBA floats, or ``None`` when it is empty."""
        return parse_hex_color(hex_color) if hex_color else None
