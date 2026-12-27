"""A long folder in a columns group, which ImGui draws as a table, on real ImGui."""

from __future__ import annotations

from collections.abc import Iterator
from typing import cast
from unittest.mock import MagicMock

import pytest
from imgui_bundle import imgui

from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory
from punt_lux.display.renderers.imgui.tree import ImGuiTreeRenderer
from punt_lux.display.replica.table_states import TableStates
from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.wire.model.elements import TreeElement
from punt_lux.wire.model.elements.tree_node import TreeNode

_ROWS = 300


class _Column:
    """One real window: an open folder of many files, in one of two columns."""

    def __init__(self) -> None:
        files = tuple(TreeNode(label=f"f{i}", id=f"f{i}") for i in range(_ROWS))
        folder = TreeNode(label="src", id="src", open=True, children=files)
        self._tree = TreeElement(id="t", nodes=(folder,))
        self._factory = MagicMock()
        self._factory.widget_state = WidgetState(TableStates())
        self.painted: list[str] = []
        self.scroll = 0.0
        self.most = 0.0
        self.goto: float | None = None  # a scroll position asked of the next frame

    def frame(self) -> None:
        self.painted.clear()
        imgui.get_io().delta_time = 1 / 60
        imgui.new_frame()
        imgui.set_next_window_pos(imgui.ImVec2(0, 0))
        imgui.set_next_window_size(imgui.ImVec2(600, 400))
        imgui.begin("files")
        if self.goto is not None:
            imgui.set_scroll_y(self.goto)
            self.goto = None
        flags = int(imgui.TableFlags_.sizing_stretch_same.value)
        assert imgui.begin_table("cols", 2, flags)
        imgui.table_next_row()
        imgui.table_next_column()
        factory = cast("ImGuiRendererFactory", self._factory)
        ImGuiTreeRenderer(self._tree, factory)._paint_widget()
        imgui.table_next_column()
        imgui.text("beside")
        imgui.end_table()
        self.scroll = imgui.get_scroll_y()
        self.most = imgui.get_scroll_max_y()
        imgui.end()
        imgui.render()

    def settle(self) -> None:
        for _ in range(4):
            self.frame()


@pytest.fixture
def column(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Column]:
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(1000, 800)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    made = _Column()
    real = imgui.tree_node_ex

    def spy(label: str, flags: int) -> bool:
        made.painted.append(label.removesuffix("##node"))
        return real(label, flags)

    monkeypatch.setattr(imgui, "tree_node_ex", spy)
    yield made
    imgui.destroy_context()


def test_only_the_rows_in_view_are_submitted(column: _Column) -> None:
    column.settle()
    assert "f0" in column.painted
    assert len(column.painted) < 40
    # The rows left out keep their room, so the scrollbar covers them all.
    assert column.most > _ROWS * imgui.get_text_line_height_with_spacing() - 400


@pytest.mark.parametrize(("share", "row"), [(0.5, "f150"), (1.0, "f299")])
def test_the_folder_scrolls_to_its_middle_and_end(
    column: _Column, share: float, row: str
) -> None:
    column.settle()
    column.goto = column.most * share
    column.settle()
    assert row in column.painted
    assert len(column.painted) < 40
