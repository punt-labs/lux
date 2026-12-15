"""CellColors — a cell's own colour wins over its column's; empty means default."""

from __future__ import annotations

from punt_lux.display.renderers.imgui.table_cell_colors import CellColors
from punt_lux.wire.model.elements.table_style import CellStyle, TableStyle

_RED = (1.0, 0.0, 0.0, 1.0)
_GREEN = (0.0, 1.0, 0.0, 1.0)


def test_a_column_colour_applies_to_its_cells() -> None:
    colors = CellColors(TableStyle(column_colors=("", "#FF0000")))
    assert colors.of("r", 1) == (_RED, None)


def test_a_column_without_a_colour_is_the_default() -> None:
    colors = CellColors(TableStyle(column_colors=("", "#FF0000")))
    assert colors.of("r", 0) == (None, None)
    assert colors.of("r", 5) == (None, None)


def test_a_cell_colour_wins_over_its_column() -> None:
    style = TableStyle(
        column_colors=("#FF0000",), cell_styles=(CellStyle("r", 0, color="#00FF00"),)
    )
    assert CellColors(style).of("r", 0) == (_GREEN, None)


def test_a_background_only_cell_keeps_the_column_text_colour() -> None:
    style = TableStyle(
        column_colors=("#FF0000",), cell_styles=(CellStyle("r", 0, bg="#00FF00"),)
    )
    assert CellColors(style).of("r", 0) == (_RED, _GREEN)
