"""CellPainter — an unstyled cell touches no ImGui state; a bad colour is ignored."""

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


def test_a_selectable_cell_aligns_through_the_selectable_text_alignment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    imgui = MagicMock()
    monkeypatch.setattr(_IMGUI, imgui)
    with CellPainter(TableStyle(column_align=("right",))).styled(
        "r", 0, "x", selectable=True
    ):
        pass
    imgui.push_style_var.assert_called_once()
    imgui.pop_style_var.assert_called_once_with(1)
    imgui.set_cursor_pos_x.assert_not_called()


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
