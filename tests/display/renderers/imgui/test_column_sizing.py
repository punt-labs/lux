"""Tests for ColumnSizing: how each child's column is sized in a columns group."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from punt_lux.display.render_loop import RenderLoop
from punt_lux.display.renderers.imgui.column_sizing import ColumnSizing
from punt_lux.wire.model.elements import (
    ButtonElement,
    CheckboxElement,
    ComboElement,
    GroupElement,
    TextElement,
)

if TYPE_CHECKING:
    from punt_lux.wire.model.elements.element_union import Element


def _server() -> RenderLoop:
    raw_dir = tempfile.mkdtemp(prefix="lux-")
    return RenderLoop(socket_path=str(Path(raw_dir) / "display.sock"))


class TestColumnSizing:
    """The Display's renderers decide how each child's column is sized."""

    @pytest.mark.parametrize(
        ("element", "expected"),
        [
            (ButtonElement(id="b", label="Go"), ColumnSizing.FIT),
            (CheckboxElement(id="c", label="On"), ColumnSizing.FIT),
            (TextElement(id="t", content="x"), ColumnSizing.STRETCH),
            (GroupElement(id="g"), ColumnSizing.STRETCH),
            (ComboElement(id="p", label="Voice", items=["a"]), ColumnSizing.STRETCH),
            (ComboElement(id="q", label="", items=["a"]), ColumnSizing.FILL),
        ],
        ids=["button", "checkbox", "text", "group", "labelled-combo", "bare-combo"],
    )
    def test_the_factory_sizes_each_kinds_column(
        self, element: Element, expected: ColumnSizing
    ) -> None:
        factory = _server()._imgui_renderer_factory
        assert ColumnSizing.of(factory(element)) is expected
