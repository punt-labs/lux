"""A cell style outlives the filter that hides its row, and returns with the row."""

from __future__ import annotations

import pytest

from punt_lux.wire.model.compositions.filtered_table_model import FilteredTableModel
from punt_lux.wire.model.elements.table import TableElement
from punt_lux.wire.model.elements.table_style import CellStyle, TableStyle
from punt_lux.wire.model.validation_walk import ElementTreeValidator

_ROWS: tuple[tuple[object, ...], ...] = (
    ("pass", "ok"),
    ("fail", "bad"),
    ("skip", "ok"),
)
_RED = CellStyle("fail", 1, color="#FF0000")


def _bound() -> tuple[TableElement, FilteredTableModel]:
    table = TableElement(
        id="t",
        columns=("Test", "Result"),
        rows=_ROWS,
        selection_mode="single",
        style=TableStyle(cell_styles=(_RED,)),
    )
    model = FilteredTableModel(
        all_rows=_ROWS, key_column=0, search_columns=(1,), table=table
    )
    return table, model


def _errors(table: TableElement) -> list[str]:
    return [e.message for e in ElementTreeValidator().validate_tree([table]).errors]


def test_a_search_that_hides_a_styled_row_is_not_an_error() -> None:
    table, model = _bound()
    model.on_search("ok")
    assert [row[0] for row in table.rows] == ["pass", "skip"]
    assert _errors(table) == []


def test_the_style_returns_with_its_row() -> None:
    table, model = _bound()
    model.on_search("ok")
    model.on_search("")
    assert table.style.cell_styles == (_RED,)
    assert [row[0] for row in table.rows] == ["pass", "fail", "skip"]


def test_a_rows_refresh_while_the_filter_hides_a_styled_row_succeeds() -> None:
    table, model = _bound()
    model.on_search("ok")
    table.apply_patch({"rows": [["pass", "ok"], ["fail", "bad"], ["new", "ok"]]})
    assert table.style.cell_styles == (_RED,)


def test_a_style_patch_naming_a_row_the_filter_hides_succeeds() -> None:
    table, model = _bound()
    model.on_search("ok")
    patch = [{"row_id": "fail", "column": 0, "bg": "#330000"}]
    table.apply_patch({"cell_styles": patch})
    assert table.style.cell_styles == (CellStyle("fail", 0, bg="#330000"),)


def test_a_style_patch_naming_no_row_of_the_dataset_is_refused() -> None:
    table, model = _bound()
    model.on_search("ok")
    patch = [{"row_id": "ghost", "column": 0, "bg": "#330000"}]
    with pytest.raises(ValueError, match="ghost"):
        table.apply_patch({"cell_styles": patch})
    assert table.style.cell_styles == (_RED,)
