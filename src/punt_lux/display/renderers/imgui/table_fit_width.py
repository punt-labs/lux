"""TableFitWidth — the width a table needs to show every column's widest cell."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final
from weakref import WeakKeyDictionary

from imgui_bundle import imgui

from punt_lux.display.fonts import FontLoader
from punt_lux.display.renderers.imgui.table_column_weights import ColumnWeights

if TYPE_CHECKING:
    from collections.abc import Callable, Hashable, Sequence

__all__ = ["FitWidthMemo", "TableFitWidth"]

_BORDER = 1.0  # one pixel: each side of the table, and between each two columns


@final
class TableFitWidth:
    """The pixel width of a table whose columns each fit their widest cell.

    A scrolling table has no width of its own: it takes the space the window
    offers. In a window that wraps its content that space is whatever the window
    already is, so the table is handed the width its content needs instead.
    """

    _columns: tuple[str, ...]
    _rows: tuple[tuple[object, ...], ...]
    __slots__ = ("_columns", "_rows")

    def __new__(
        cls, columns: tuple[str, ...], rows: tuple[tuple[object, ...], ...]
    ) -> Self:
        self = super().__new__(cls)
        self._columns = columns
        self._rows = rows
        return self

    def pixels(self) -> float:
        """Return the outer width: each column's text and padding, plus the borders.

        An estimate cheap enough for every frame: each column's text is taken to
        be widest where it has the most characters.
        """
        widest = ColumnWeights().widest_texts(self._columns, self._rows)
        text = sum(map(self._painted, widest))
        return text + self._chrome(imgui.get_style().cell_padding.x)

    def stretched(self, weights: Sequence[float], *, sortable: bool) -> float:
        """Return the outer width when the columns divide it by ``weights``.

        Each column gets its weight's part of the text room, so the table is as
        wide as the column that is tightest for its weight makes it. A column is
        measured by its cell painted widest, among the first 200 rows. A sortable
        heading keeps room for its arrow. A column of weight zero asks for none.
        """
        arrow = imgui.get_font_size() if sortable else 0.0
        with FontLoader.header_face():
            headings = [self._painted(name) + arrow for name in self._columns]
        columns = ColumnWeights().cell_texts(len(self._columns), self._rows)
        cells = (max(map(self._painted, texts), default=0.0) for texts in columns)
        # A pixel to spare: ImGui cuts each column's width down to a whole one.
        per_weight = max(
            (
                (max(cell, heading) + 1.0) / weight
                for cell, heading, weight in zip(cells, headings, weights, strict=True)
                if weight > 0.0
            ),
            default=0.0,
        )
        pad = imgui.get_style().cell_padding.x
        return per_weight * sum(weights) + self._chrome(pad)

    @staticmethod
    def _painted(text: str) -> float:
        """Return the width ``text`` is painted at in the current face."""
        return imgui.calc_text_size(text, hide_text_after_double_hash=True).x

    def _chrome(self, pad: float) -> float:
        """Return the width the padding and borders take."""
        count = len(self._columns)
        return 2.0 * pad * count + (count + 1) * _BORDER


@final
class FitWidthMemo:
    """Each table's last measured width, kept until its content or font changes.

    A table is painted every frame, and reading all its cells costs more than a
    frame should pay for a width that has not moved.
    """

    _held: WeakKeyDictionary[object, tuple[Hashable, float]]
    __slots__ = ("_held",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._held = WeakKeyDictionary()
        return self

    def width(
        self, table: object, content: Hashable, measure: Callable[[], float]
    ) -> float:
        """Return ``table``'s width, measured again only when something changed."""
        line = imgui.get_text_line_height()
        pad = imgui.get_style().cell_padding.x
        measured = (content, FontLoader.in_force(), line, pad)
        held = self._held.get(table)
        if held is None or held[0] != measured:
            held = self._held[table] = (measured, measure())
        return held[1]
