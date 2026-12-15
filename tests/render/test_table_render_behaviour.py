"""What a table looks like in real ImGui, driven from its wire form.

Only the element's public wire (``from_dict``) and the adapter's paint are used,
so each test states a behaviour a user sees: numbers sit at the right edge of
their column, a coloured cell paints in its colour, new column widths apply when
the table is shown again, and a short table is as tall as its rows.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock

import pytest
from imgui_bundle import imgui

from punt_lux.display.renderers.imgui.table import ImGuiTableRenderer
from punt_lux.display.renderers.imgui.table_row_painter import TableRowPainter
from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.wire.model.elements.table import TableElement

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory

type Frame = Callable[[Callable[[], None]], None]


def _table(**extra: object) -> TableElement:
    wire: dict[str, object] = {
        "kind": "table",
        "id": "t",
        "columns": ["Name", "Score"],
        "rows": [["Alice", "42"], ["Bob", "7"]],
        **extra,
    }
    return TableElement.from_dict(wire)


def _paint(frame: Frame, elem: TableElement) -> None:
    factory = MagicMock()
    factory.widget_state = WidgetState()
    renderer = ImGuiTableRenderer(elem, cast("ImGuiRendererFactory", factory))
    frame(renderer._paint_widget)


def _cell_text_probe(monkeypatch: pytest.MonkeyPatch) -> dict[str, tuple[float, ...]]:
    """Record, per painted text, its left edge and the text colour in force."""
    seen: dict[str, tuple[float, ...]] = {}
    real_text = imgui.text

    def probe(text: str) -> None:
        real_text(text)
        color = imgui.get_style_color_vec4(imgui.Col_.text)
        seen[text] = (
            imgui.get_item_rect_min().x,
            color.x,
            color.y,
            color.z,
        )

    monkeypatch.setattr(imgui, "text", probe)
    return seen


def test_a_right_aligned_column_puts_its_numbers_at_the_right_edge(
    frame: Frame, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen = _cell_text_probe(monkeypatch)
    _paint(frame, _table())
    left_edge = seen["42"][0]
    _paint(frame, _table(column_align=["left", "right"]))
    assert seen["42"][0] > left_edge + 20.0


def test_a_coloured_cell_paints_its_text_in_that_colour(
    frame: Frame, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen = _cell_text_probe(monkeypatch)
    cells = [{"row_id": "Bob", "column": 1, "color": "#FF0000"}]
    _paint(frame, _table(cell_styles=cells))
    assert seen["7"][1:] == (1.0, 0.0, 0.0)
    assert seen["42"][1:] != (1.0, 0.0, 0.0)


def _second_column_ratio(
    frame: Frame, monkeypatch: pytest.MonkeyPatch, widths: list[float]
) -> float:
    """Show the table twice with ``widths``; return column 1's width over column 0's."""
    seen: list[tuple[float, float]] = []

    def paint_plain(_painter: TableRowPainter, _pairs: object, _cols: int) -> None:
        imgui.table_next_row()
        imgui.table_next_column()
        first = imgui.get_content_region_avail().x
        imgui.table_next_column()
        seen.append((first, imgui.get_content_region_avail().x))

    monkeypatch.setattr(TableRowPainter, "paint_plain", paint_plain)
    for _ in range(2):
        _paint(frame, _table(column_widths=widths, flags=["borders", "resizable"]))
    first, second = seen[-1]
    return second / first


def test_new_column_widths_apply_when_the_table_is_shown_again(
    frame: Frame, monkeypatch: pytest.MonkeyPatch
) -> None:
    even = _second_column_ratio(frame, monkeypatch, [1.0, 1.0])
    skewed = _second_column_ratio(frame, monkeypatch, [1.0, 3.0])
    assert even == pytest.approx(1.0, rel=0.1)
    assert skewed == pytest.approx(3.0, rel=0.2)


def _height_used(frame: Frame, rows: int) -> float:
    """Return how far painting a table of ``rows`` rows moved the cursor down."""
    elem = _table(rows=[[f"r{i}", str(i)] for i in range(rows)])
    moved: list[float] = []

    def body() -> None:
        before = imgui.get_cursor_pos().y
        factory = MagicMock()
        factory.widget_state = WidgetState()
        ImGuiTableRenderer(elem, cast("ImGuiRendererFactory", factory))._paint_widget()
        moved.append(imgui.get_cursor_pos().y - before)

    frame(body)
    return moved[0]


def test_a_short_table_is_no_taller_than_its_rows(frame: Frame) -> None:
    assert _height_used(frame, 3) < 150.0


def test_a_long_table_still_fills_the_frame(frame: Frame) -> None:
    assert _height_used(frame, 500) > 300.0
