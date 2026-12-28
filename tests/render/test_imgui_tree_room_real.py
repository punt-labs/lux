"""How tall a filtered tree is: in a frame fitting it, and beside what follows it."""

from __future__ import annotations

from collections.abc import Iterator
from typing import cast
from unittest.mock import MagicMock, patch

import pytest
from imgui_bundle import imgui

from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory
from punt_lux.display.renderers.imgui.log_room import LogRoom
from punt_lux.display.renderers.imgui.tree import ImGuiTreeRenderer
from punt_lux.display.renderers.imgui.tree_filter import TreeFilter
from punt_lux.display.replica.content_fit import ContentFit
from punt_lux.display.replica.table_states import TableStates
from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.wire.model.elements import TreeElement
from punt_lux.wire.model.elements.button import ButtonElement
from punt_lux.wire.model.elements.tree_node import TreeNode
from punt_lux.wire.model.identity import HubId, HubScopedKey


class _Frame:
    """One real window holding a filtered tree, and perhaps a button under it."""

    def __init__(
        self, rows: int, *, below: bool, size: float = 0.0, name: str = "f"
    ) -> None:
        self.tree = TreeElement(
            id="t",
            filter=True,
            nodes=tuple(TreeNode(label=f"{name}{i}", id=f"f{i}") for i in range(rows)),
        )
        self._state = WidgetState(TableStates())
        self._size = size
        self._below = below
        self._room = LogRoom()
        after = (ButtonElement(id="b", label="Refresh"),) if below else ()
        self._room.assign((self.tree, *after))
        self._fit = ContentFit()
        self.height = 0.0
        self.width = 0.0
        self.overflow = 0.0

    def frame(self) -> None:
        imgui.get_io().delta_time = 1 / 60
        imgui.new_frame()
        imgui.set_next_window_pos(imgui.ImVec2(0, 0))
        if self._size:
            imgui.set_next_window_size(imgui.ImVec2(400, self._size))
        else:
            # A content-fit frame's cap, as the Display gives it.
            imgui.set_next_window_size_constraints(
                imgui.ImVec2(100, 100), imgui.ImVec2(600, 600)
            )
        imgui.begin("files")
        if not self._size:
            self._fit.follow(imgui.internal.get_current_window(), imgui)
        factory = MagicMock()
        factory.widget_state = self._state
        factory.arrival.log_room = self._room
        factory.popups.scene = HubScopedKey(HubId.stub(), "files")
        ImGuiTreeRenderer(
            self.tree, cast("ImGuiRendererFactory", factory)
        )._paint_widget()
        if self._below:
            imgui.button("Refresh")
        self.height = imgui.get_window_size().y
        self.width = imgui.get_window_size().x
        self.overflow = imgui.get_scroll_max_y()
        imgui.end()
        imgui.render()

    def type(self, text: str) -> None:
        """Put ``text`` in the box, as typing it would, and let the frame react."""
        TreeFilter.of(self._state, "t")._text = text
        self.settle()

    def settle(self, frames: int = 12) -> None:
        for _ in range(frames):
            self.frame()


@pytest.fixture(autouse=True)
def imgui_context() -> Iterator[None]:
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(1000, 800)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    yield
    imgui.destroy_context()


def test_a_fitting_frame_opens_tall_enough_for_the_rows() -> None:
    frame = _Frame(12, below=False)
    frame.settle()
    assert frame.height > 12 * imgui.get_text_line_height_with_spacing()
    assert frame.overflow == 0


def test_a_fitting_frame_opens_wide_enough_for_the_names() -> None:
    frame = _Frame(5, below=False, name="a_file_name_of_a_usual_length_")
    frame.settle()
    assert frame.width > imgui.calc_text_size("a_file_name_of_a_usual_length_0").x


def test_a_long_tree_in_a_fitting_frame_keeps_one_height() -> None:
    frame = _Frame(300, below=False)
    frame.settle()
    heights = set()
    for _ in range(10):
        frame.frame()
        heights.add(frame.height)
    assert len(heights) == 1
    # The frame itself never scrolls, so the box cannot be scrolled away.
    assert frame.overflow == 0


def test_a_fitting_frame_keeps_its_height_while_the_person_filters() -> None:
    frame = _Frame(12, below=False)
    frame.settle()
    opened = frame.height
    frame.type("f11")
    assert frame.height == opened
    frame.type("")
    assert frame.height == opened


def test_a_last_tree_takes_the_room_of_its_frame() -> None:
    frame = _Frame(300, below=False, size=700)
    frame.settle()
    assert frame.overflow == 0


@pytest.mark.parametrize("selected", ["", "f250"])
def test_a_long_folder_in_a_column_paints_and_scrolls(selected: str) -> None:
    # A columns group is a table, where ImGui's list clipper cannot run.
    tree = TreeElement(
        id="t",
        selection_mode="single",
        selected_node_ids=frozenset({selected} if selected else ()),
        nodes=tuple(TreeNode(label=f"f{i}", id=f"f{i}") for i in range(300)),
    )
    factory = MagicMock()
    factory.widget_state = WidgetState(TableStates())
    painted: list[str] = []
    real = imgui.tree_node_ex

    def spy(label: str, flags: int) -> bool:
        painted.append(label)
        return real(label, flags)

    heights: list[float] = []
    top = 0.0
    with patch.object(imgui, "tree_node_ex", spy):
        for _ in range(12):
            painted.clear()
            imgui.get_io().delta_time = 1 / 60
            imgui.new_frame()
            imgui.set_next_window_size(imgui.ImVec2(600, 400))
            imgui.begin("files")
            assert imgui.begin_table("cols", 2)
            imgui.table_next_row()
            imgui.table_next_column()
            ImGuiTreeRenderer(
                tree, cast("ImGuiRendererFactory", factory)
            )._paint_widget()
            imgui.table_next_column()
            imgui.text("beside")
            imgui.end_table()
            top = imgui.get_scroll_y()
            heights.append(imgui.get_scroll_max_y())
            imgui.end()
            imgui.render()
    line = 17.0
    assert heights[-1] > 300 * line - 400
    assert len(painted) < 40
    if selected:
        assert top > 200 * line
        assert f"{selected}##node" in painted


def test_what_follows_a_tall_tree_stays_in_the_frame() -> None:
    frame = _Frame(300, below=True, size=700)
    frame.settle()
    assert frame.overflow == 0
