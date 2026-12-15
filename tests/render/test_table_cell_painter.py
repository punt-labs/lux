"""CellPainter — an unstyled cell touches no ImGui state; colours parse once."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from punt_lux.display.renderers.imgui.table_cell_painter import CellPainter
from punt_lux.wire.model.elements.table_style import CellStyle, TableStyle

_IMGUI = "punt_lux.display.renderers.imgui.table_cell_painter.imgui"


def test_an_unstyled_cell_makes_no_imgui_call(monkeypatch: pytest.MonkeyPatch) -> None:
    imgui = MagicMock()
    monkeypatch.setattr(_IMGUI, imgui)
    with CellPainter(TableStyle()).styled("r", 0, "x"):
        pass
    assert imgui.method_calls == []


def test_a_left_aligned_uncoloured_column_is_unstyled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    imgui = MagicMock()
    monkeypatch.setattr(_IMGUI, imgui)
    style = TableStyle(column_align=("left",), column_colors=("",))
    with CellPainter(style).styled("r", 0, "x"):
        pass
    assert imgui.method_calls == []


def test_colours_are_parsed_once_not_per_cell(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    def counting(value: str) -> tuple[float, float, float, float]:
        calls.append(value)
        return (1.0, 0.0, 0.0, 1.0)

    monkeypatch.setattr(
        "punt_lux.display.renderers.imgui.table_cell_colors.parse_hex_color",
        counting,
    )
    imgui = MagicMock()
    monkeypatch.setattr(_IMGUI, imgui)
    style = TableStyle(
        column_colors=("", "#FF0000"),
        cell_styles=(CellStyle("r", 0, color="#00FF00"),),
    )
    painter = CellPainter(style)
    parsed = len(calls)
    for _ in range(50):
        for column in (0, 1, 2):
            with painter.styled("r", column, "x"):
                pass
    assert len(calls) == parsed


def test_an_empty_colour_is_never_parsed(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    def counting(value: str) -> tuple[float, float, float, float]:
        calls.append(value)
        return (0.0, 0.0, 0.0, 1.0)

    monkeypatch.setattr(
        "punt_lux.display.renderers.imgui.table_cell_colors.parse_hex_color",
        counting,
    )
    CellPainter(TableStyle(column_colors=("", "")))
    assert calls == []


def test_the_text_colour_is_popped_when_the_cell_paint_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    imgui = MagicMock()
    monkeypatch.setattr(_IMGUI, imgui)
    style = TableStyle(cell_styles=(CellStyle("r", 0, color="#FF0000"),))
    painter = CellPainter(style)
    with pytest.raises(RuntimeError, match="boom"), painter.styled("r", 0, "x"):
        raise RuntimeError("boom")
    imgui.pop_style_color.assert_called_once()
