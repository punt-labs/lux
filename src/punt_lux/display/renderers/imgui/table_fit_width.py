"""TableFitWidth — the width a table needs to show every column's widest cell."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from imgui_bundle import imgui

from punt_lux.display.renderers.imgui.table_column_weights import ColumnWeights

if TYPE_CHECKING:
    from collections.abc import Sequence

__all__ = ["TableFitWidth"]

_BORDER = 1.0  # one pixel: each side of the table, and between each two columns


@final
class TableFitWidth:
    """The pixel width of a table whose columns each fit their widest cell.

    A scrolling table has no width of its own: it takes the space the window
    offers. In a window that wraps its content that space is whatever the window
    already is, so the table is handed the width its content needs instead.
    """

    _widest: Sequence[str]
    __slots__ = ("_widest",)

    def __new__(
        cls, columns: tuple[str, ...], rows: tuple[tuple[object, ...], ...]
    ) -> Self:
        self = super().__new__(cls)
        self._widest = ColumnWeights().widest_texts(columns, rows)
        return self

    def pixels(self) -> float:
        """Return the outer width: each column's text and padding, plus the borders."""
        pad = imgui.get_style().cell_padding.x
        text = sum(
            imgui.calc_text_size(widest, hide_text_after_double_hash=True).x
            for widest in self._widest
        )
        borders = len(self._widest) + 1
        return text + 2.0 * pad * len(self._widest) + borders * _BORDER
