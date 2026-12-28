"""A selection sent by the program is scrolled to, once, over real ImGui."""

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
from punt_lux.wire.model.identity import HubId, HubScopedKey

_LONG = "a_rather_long_file_name_that_will_not_fit_" * 3


class _Window:
    """A real window that scrolls both ways and paints whatever tree it is sent."""

    def __init__(self) -> None:
        self._state = WidgetState(TableStates())
        self.scroll = (0.0, 0.0)

    def frame(
        self, selected: str, *, to_top: bool = False, scroll_x: float | None = None
    ) -> None:
        nodes = tuple(TreeNode(label=f"file_{i:03d}", id=f"f{i}") for i in range(400))
        deep = TreeNode(label=_LONG, id="deep")
        for depth in range(6):
            deep = TreeNode(
                label=f"d{depth}", id=f"d{depth}", open=True, children=(deep,)
            )
        tree = TreeElement(
            id="t",
            selection_mode="single",
            selected_node_ids=frozenset({selected} if selected else ()),
            nodes=(*nodes, deep),
        )
        imgui.get_io().delta_time = 1 / 60
        imgui.new_frame()
        imgui.set_next_window_pos(imgui.ImVec2(0, 0))
        imgui.set_next_window_size(imgui.ImVec2(300, 300))
        imgui.begin("files", flags=imgui.WindowFlags_.horizontal_scrollbar.value)
        if to_top:
            imgui.set_scroll_x(0)
            imgui.set_scroll_y(0)
        if scroll_x is not None:
            imgui.set_scroll_x(scroll_x)
        factory = MagicMock()
        factory.widget_state = self._state
        factory.popups.scene = HubScopedKey(HubId.stub(), "files")
        ImGuiTreeRenderer(tree, cast("ImGuiRendererFactory", factory))._paint_widget()
        self.scroll = (imgui.get_scroll_x(), imgui.get_scroll_y())
        imgui.end()
        imgui.render()

    def settle(self, selected: str) -> None:
        for _ in range(5):
            self.frame(selected)


@pytest.fixture
def window() -> Iterator[_Window]:
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(1000, 800)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    made = _Window()
    made.settle("")
    yield made
    imgui.destroy_context()


def test_a_selected_row_far_down_is_scrolled_to(window: _Window) -> None:
    window.settle("f300")
    assert window.scroll[1] > 1000
    assert window.scroll[0] == 0


def test_following_a_deep_long_name_never_scrolls_sideways(window: _Window) -> None:
    window.settle("deep")
    assert window.scroll[1] > 1000
    assert window.scroll[0] == 0


def test_a_sideways_scroll_the_person_made_is_kept(window: _Window) -> None:
    window.settle("f300")
    window.frame("f300", scroll_x=40.0)
    window.settle("deep")
    assert window.scroll[0] == 40.0


def test_a_row_already_in_view_does_not_move_the_window(window: _Window) -> None:
    window.settle("f3")
    assert window.scroll == (0, 0)


def test_the_person_is_not_pulled_back(window: _Window) -> None:
    window.settle("f300")
    window.frame("f300", to_top=True)
    window.settle("f300")
    assert window.scroll == (0, 0)
