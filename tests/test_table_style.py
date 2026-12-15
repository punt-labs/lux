"""TableStyle — per-column alignment and colour and per-cell colour on the wire.

Roundtrip (build, encode, decode, equal), decode rejection of malformed values,
the patch path, and self-validation of references to columns and rows.
"""

from __future__ import annotations

import re
from typing import Any, cast

import pytest

from punt_lux.wire.model.agent_factory import agent_element_factory
from punt_lux.wire.model.elements.table import TableElement
from punt_lux.wire.model.elements.table_style import Align, CellStyle, TableStyle
from punt_lux.wire.model.validation_walk import ElementTreeValidator


def _roundtrip(table: TableElement) -> TableElement:
    restored = agent_element_factory().element_from_dict(table.to_dict())
    assert isinstance(restored, TableElement)
    return restored


def _table(**kwargs: Any) -> TableElement:
    return TableElement(
        id="t",
        columns=("Name", "Score"),
        rows=(("Alice", 95), ("Bob", 87)),
        **kwargs,
    )


def _wire(**extra: object) -> dict[str, object]:
    return {
        "kind": "table",
        "id": "t",
        "columns": ["Name", "Score"],
        "rows": [["Alice", 95]],
        **extra,
    }


def _decode(wire: dict[str, object]) -> object:
    return agent_element_factory().element_from_dict(wire)


class TestRoundtrip:
    def test_default_style_is_plain_and_emits_no_style_fields(self) -> None:
        wire = _table().to_dict()
        assert _table().style.is_plain
        assert not {"column_align", "column_colors", "cell_styles"} & wire.keys()

    def test_column_align_roundtrips(self) -> None:
        style = TableStyle(column_align=("left", "right"))
        assert _roundtrip(_table(style=style)).style.column_align == ("left", "right")

    def test_column_colors_roundtrip(self) -> None:
        style = TableStyle(column_colors=("", "#FF0000"))
        assert _roundtrip(_table(style=style)).style.column_colors == ("", "#FF0000")

    def test_cell_styles_roundtrip(self) -> None:
        cells = (
            CellStyle(row_id="Alice", column=1, color="#00FF00"),
            CellStyle(row_id="Bob", column=1, bg="#FF000080"),
        )
        restored = _roundtrip(_table(style=TableStyle(cell_styles=cells)))
        assert restored.style.cell_styles == cells

    def test_style_equals_after_the_full_roundtrip(self) -> None:
        style = TableStyle(
            column_align=("center", "right"),
            column_colors=("#111111", ""),
            cell_styles=(CellStyle(row_id="Bob", column=0, color="#222222"),),
        )
        assert _roundtrip(_table(style=style)).style == style

    def test_cell_style_wire_omits_the_unset_colour(self) -> None:
        wire = _table(
            style=TableStyle(cell_styles=(CellStyle("Bob", 1, bg="#102030"),))
        ).to_dict()
        assert wire["cell_styles"] == [{"row_id": "Bob", "column": 1, "bg": "#102030"}]


class TestLookup:
    def test_columns_past_the_list_are_left_aligned_and_uncoloured(self) -> None:
        style = TableStyle(column_align=("right",), column_colors=("#FFFFFF",))
        assert style.align_of(0) == "right"
        assert style.align_of(1) == "left"
        assert style.color_of(1) == ""

    def test_cell_lookup_is_keyed_by_row_id_and_column(self) -> None:
        cell = CellStyle("Bob", 1, color="#ABCDEF")
        assert TableStyle(cell_styles=(cell,)).cell_lookup() == {("Bob", 1): cell}


class TestDecodeRejects:
    @pytest.mark.parametrize(
        ("field", "value", "fragment"),
        [
            ("column_align", "right", "column_align must be a list"),
            ("column_align", ["middle"], "column_align[0] must be one of"),
            ("column_colors", ["red"], "column_colors[0]"),
            ("column_colors", [3], "column_colors[0]"),
            ("cell_styles", {"row_id": "a"}, "cell_styles must be a list"),
            ("cell_styles", ["x"], "cell_styles[0] must be an object"),
            ("cell_styles", [{"column": 0, "color": "#FFFFFF"}], "row_id"),
            ("cell_styles", [{"row_id": "a", "column": -1, "bg": "#FFFFFF"}], "column"),
            (
                "cell_styles",
                [{"row_id": "a", "column": True, "bg": "#FFFFFF"}],
                "column",
            ),
            ("cell_styles", [{"row_id": "a", "column": 0}], "neither"),
            (
                "cell_styles",
                [{"row_id": "a", "column": 0, "color": "#GGGGGG"}],
                "cell_styles[0]: color",
            ),
        ],
    )
    def test_malformed_style_is_a_decode_error(
        self, field: str, value: object, fragment: str
    ) -> None:
        with pytest.raises(ValueError, match=re.escape(fragment)):
            _decode(_wire(**{field: value}))


class TestPatch:
    def test_patch_replaces_each_style_field(self) -> None:
        table = _table()
        table.apply_patch(
            {
                "column_align": ["left", "right"],
                "column_colors": ["", "#010203"],
                "cell_styles": [{"row_id": "Bob", "column": 1, "color": "#040506"}],
            }
        )
        assert table.style == TableStyle(
            column_align=("left", "right"),
            column_colors=("", "#010203"),
            cell_styles=(CellStyle("Bob", 1, color="#040506"),),
        )

    def test_bad_patch_value_leaves_the_style_unchanged(self) -> None:
        table = _table(style=TableStyle(column_align=("right",)))
        with pytest.raises(ValueError, match="column_align"):
            table.apply_patch({"column_align": ["sideways"]})
        assert table.style.column_align == ("right",)

    def test_resolved_props_report_the_style(self) -> None:
        props = _table(
            style=TableStyle(
                column_align=("left", "right"), column_colors=("", "#fff000")
            )
        ).resolved_props()
        assert props["column_align"] == ["left", "right"]
        assert props["column_colors"] == ["", "#fff000"]


class TestValidate:
    @staticmethod
    def _messages(table: TableElement) -> list[str]:
        return [e.message for e in ElementTreeValidator().validate_tree([table]).errors]

    def test_well_formed_style_is_valid(self) -> None:
        style = TableStyle(
            column_align=("left", "right"),
            column_colors=("", "#FF0000"),
            cell_styles=(CellStyle("Bob", 1, color="#00FF00"),),
        )
        assert self._messages(_table(style=style)) == []

    def test_more_aligns_than_columns_is_an_error(self) -> None:
        style = TableStyle(column_align=("left", "left", "right"))
        assert any("column_align" in m for m in self._messages(_table(style=style)))

    def test_more_colors_than_columns_is_an_error(self) -> None:
        style = TableStyle(column_colors=("", "", "#FFFFFF"))
        assert any("column_colors" in m for m in self._messages(_table(style=style)))

    def test_cell_style_naming_no_column_is_an_error(self) -> None:
        style = TableStyle(cell_styles=(CellStyle("Bob", 5, color="#FFFFFF"),))
        assert any("column 5" in m for m in self._messages(_table(style=style)))

    def test_a_style_whose_row_goes_absent_after_it_was_vetted_is_dormant(self) -> None:
        style = TableStyle(cell_styles=(CellStyle("Bob", 0, color="#FFFFFF"),))
        table = _table(style=style)
        assert self._messages(table) == []
        table.apply_patch({"rows": [["Ann", 1]]})
        assert self._messages(table) == []

    def test_a_styled_row_matching_several_rows_is_an_error(self) -> None:
        table = TableElement(
            id="t",
            columns=("Name",),
            rows=(("a",), ("a",), ("a",)),
            style=TableStyle(cell_styles=(CellStyle("a", 0, color="#FFFFFF"),)),
        )
        assert any(
            "(row 'a', column 0)" in m and "matches 3 rows" in m and "unique" in m
            for m in self._messages(table)
        )

    def test_cell_styles_need_an_in_range_key_column(self) -> None:
        table = TableElement(
            id="t",
            columns=("Name",),
            rows=(("a",),),
            key_column=4,
            style=TableStyle(cell_styles=(CellStyle("a", 0, color="#FFFFFF"),)),
        )
        assert any("key_column 4" in m for m in self._messages(table))

    def test_more_widths_than_columns_is_an_error(self) -> None:
        table = TableElement(id="t", columns=("A",), column_widths=(1.0, 2.0))
        assert any("column_widths" in m for m in self._messages(table))


class TestConstructorsValidate:
    def test_an_empty_row_id_is_refused(self) -> None:
        with pytest.raises(ValueError, match="row_id"):
            CellStyle("", 0, color="#FFFFFF")

    def test_a_bad_alignment_cannot_be_built(self) -> None:
        with pytest.raises(ValueError, match="column_align"):
            TableStyle(column_align=(cast("Align", "middle"),))

    def test_a_bad_column_colour_cannot_be_built(self) -> None:
        with pytest.raises(ValueError, match="column_colors"):
            TableStyle(column_colors=("zzz",))

    def test_a_bad_cell_colour_cannot_be_built(self) -> None:
        with pytest.raises(ValueError, match="color"):
            CellStyle("a", 0, color="zzz")


class TestStyleSettingWritesNothingOnFailure:
    @staticmethod
    def _table() -> TableElement:
        return TableElement(
            id="t",
            columns=("Name", "Score"),
            rows=(("Bob", 1), ("Ann", 2)),
            style=TableStyle(column_align=("left", "right")),
        )

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("cell_styles", [{"row_id": "Zed", "column": 0, "color": "#FFFFFF"}]),
            ("cell_styles", [{"row_id": "Bob", "column": 9, "color": "#FFFFFF"}]),
            ("column_align", ["left", "left", "right"]),
        ],
    )
    def test_a_bad_patch_raises_and_leaves_the_style(
        self, field: str, value: object
    ) -> None:
        table = self._table()
        before = table.style
        with pytest.raises(ValueError, match=r"."):
            table.apply_patch({field: value})
        assert table.style == before


def test_a_cell_style_error_names_the_row_and_the_column() -> None:
    style = TableStyle(cell_styles=(CellStyle("Bob", 5, color="#FFFFFF"),))
    table = TableElement(
        id="t", columns=("Name", "Score"), rows=(("Bob", 1),), style=style
    )
    messages = [e.message for e in ElementTreeValidator().validate_tree([table]).errors]
    assert "cell_styles (row 'Bob', column 5): no such column" in messages
