"""CellColors — a cell's own colour wins over its column's; empty is the theme's."""

from __future__ import annotations

from typing import TYPE_CHECKING

from punt_lux.display.renderers.imgui.table_cell_colors import CellColors
from punt_lux.display.renderers.imgui.table_cell_fill import RgbaFill, ThemeFill
from punt_lux.display.renderers.imgui.table_text_color import RgbaText, ThemeText
from punt_lux.wire.model.elements.table_style import CellStyle, TableStyle

if TYPE_CHECKING:
    import pytest

_RED = (1.0, 0.0, 0.0, 1.0)
_GREEN = (0.0, 1.0, 0.0, 1.0)


def test_a_column_colour_applies_to_its_cells() -> None:
    colors = CellColors(TableStyle(column_colors=("", "#FF0000")))
    assert colors.of("r", 1).text == RgbaText(_RED)


def test_a_column_without_a_colour_is_the_theme_default() -> None:
    colors = CellColors(TableStyle(column_colors=("", "#FF0000")))
    assert colors.of("r", 0).text == ThemeText()
    assert colors.of("r", 5).text == ThemeText()


def test_a_cell_without_a_background_has_the_theme_fill() -> None:
    colors = CellColors(TableStyle(column_colors=("", "#FF0000")))
    assert colors.of("r", 1).fill == ThemeFill()


def test_a_cell_colour_wins_over_its_column() -> None:
    style = TableStyle(
        column_colors=("#FF0000",), cell_styles=(CellStyle("r", 0, color="#00FF00"),)
    )
    assert CellColors(style).of("r", 0).text == RgbaText(_GREEN)


def test_a_background_only_cell_keeps_the_column_text_colour() -> None:
    style = TableStyle(
        column_colors=("#FF0000",), cell_styles=(CellStyle("r", 0, bg="#00FF00"),)
    )
    look = CellColors(style).of("r", 0)
    assert (look.text, look.fill) == (RgbaText(_RED), RgbaFill(_GREEN))


def test_a_look_that_changes_nothing_is_plain() -> None:
    assert CellColors(TableStyle()).of("r", 0).is_plain


def test_a_coloured_look_is_not_plain() -> None:
    colors = CellColors(TableStyle(column_colors=("#FF0000",)))
    assert not colors.of("r", 0).is_plain


def test_equal_styles_share_one_resolution(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    def counting(value: str) -> tuple[float, float, float, float]:
        calls.append(value)
        return _RED

    monkeypatch.setattr(
        "punt_lux.display.renderers.imgui.table_text_color.parse_hex_color",
        counting,
    )
    for _ in range(30):
        CellColors.of_style(TableStyle(column_colors=("#ABCDEF",)))
    assert len(calls) == 1
