"""CellPainter — an unstyled cell touches no ImGui state; colours parse once."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest

from punt_lux.display.renderers.imgui.table_cell_painter import CellPainter
from punt_lux.wire.model.elements.table_style import CellStyle, TableStyle

if TYPE_CHECKING:
    from collections.abc import Callable

_MODULES = (
    "punt_lux.display.renderers.imgui.table_cell_painter",
    "punt_lux.display.renderers.imgui.table_text_color",
    "punt_lux.display.renderers.imgui.table_cell_fill",
)


def _spy(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Replace ImGui in every module a styled cell paints through, with one spy."""
    imgui = MagicMock()
    for module in _MODULES:
        monkeypatch.setattr(f"{module}.imgui", imgui)
    return imgui


def test_an_unstyled_cell_makes_no_imgui_call(monkeypatch: pytest.MonkeyPatch) -> None:
    imgui = _spy(monkeypatch)
    with CellPainter(TableStyle()).styled("r", 0, "x"):
        pass
    assert imgui.method_calls == []


def test_a_left_aligned_uncoloured_column_is_unstyled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    imgui = _spy(monkeypatch)
    style = TableStyle(column_align=("left",), column_colors=("",))
    with CellPainter(style).styled("r", 0, "x"):
        pass
    assert imgui.method_calls == []


def _count_parses(
    monkeypatch: pytest.MonkeyPatch,
    counting: Callable[[str], tuple[float, float, float, float]],
) -> None:
    """Route both colour families' hex parsing through ``counting``."""
    for module in ("table_text_color", "table_cell_fill"):
        monkeypatch.setattr(
            f"punt_lux.display.renderers.imgui.{module}.parse_hex_color", counting
        )


def test_colours_are_parsed_once_not_per_cell(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    def counting(value: str) -> tuple[float, float, float, float]:
        calls.append(value)
        return (1.0, 0.0, 0.0, 1.0)

    _count_parses(monkeypatch, counting)
    _spy(monkeypatch)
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

    _count_parses(monkeypatch, counting)
    CellPainter(TableStyle(column_colors=("", "")))
    assert calls == []


def test_the_text_colour_is_popped_when_the_cell_paint_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    imgui = _spy(monkeypatch)
    style = TableStyle(cell_styles=(CellStyle("r", 0, color="#FF0000"),))
    painter = CellPainter(style)
    with pytest.raises(RuntimeError, match="boom"), painter.styled("r", 0, "x"):
        raise RuntimeError("boom")
    imgui.pop_style_color.assert_called_once()
