"""Tree rows touch: every pixel between two takes the mouse, on real ImGui."""

from __future__ import annotations

from collections.abc import Iterator
from itertools import pairwise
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
from punt_lux.wire.model.node_selection_interaction import NodeSelected
from punt_lux.wire.model.node_toggle_interaction import NodeToggled

_LAST = 6


class _Window:
    """One real window painting a tree, recording where each row was drawn."""

    def __init__(self, *, filtered: bool, columns: bool, flat: bool) -> None:
        inner = (TreeNode(label="x", id="x"),)
        nodes = (
            TreeNode(label="pkg", id="pkg", open=True, children=inner),
            TreeNode(label="docs", id="docs", children=inner),
            TreeNode(label="new", id="new", open=True, children_state="unloaded"),
            *(TreeNode(label=f"f{i}", id=f"f{i}") for i in range(8)),
        )
        self.tree = TreeElement(
            id="t", nodes=nodes, selection_mode="single", filter=filtered, flat=flat
        )
        self.selected: list[str] = []
        self.toggled: list[str] = []
        self.tree.add_handler(NodeSelected, lambda e: self.selected.append(e.node_id))
        self.tree.add_handler(NodeToggled, lambda e: self.toggled.append(e.node_id))
        self._factory = MagicMock()
        self._factory.widget_state = WidgetState(TableStates())
        self._factory.popups.scene = HubScopedKey(HubId.stub(), "files")
        self._factory.arrival.log_room.fills.return_value = False
        self._columns = columns
        self.rows: list[tuple[float, float]] = []
        self.end = (0.0, 0.0)

    def frame(self) -> None:
        self.rows.clear()
        imgui.get_io().delta_time = 1 / 60
        imgui.new_frame()
        imgui.set_next_window_pos(imgui.ImVec2(0, 0))
        imgui.set_next_window_size(imgui.ImVec2(600, 700))
        imgui.begin("files")
        factory = cast("ImGuiRendererFactory", self._factory)
        renderer = ImGuiTreeRenderer(self.tree, factory)
        if self._columns:
            assert imgui.begin_table("cols", 2)
            imgui.table_next_row()
            imgui.table_next_column()
            renderer._paint_widget()
            imgui.table_next_column()
            imgui.text("beside")
            imgui.end_table()
        else:
            renderer._paint_widget()
        # Where the next thing goes, and the height the window scrolls or fits to.
        most = imgui.internal.get_current_window().dc.cursor_max_pos.y
        self.end = (imgui.get_cursor_pos_y(), most)
        imgui.end()
        imgui.render()

    def settle(self) -> None:
        for _ in range(4):
            self.frame()

    def note_row(self) -> None:
        top, bottom = imgui.get_item_rect_min(), imgui.get_item_rect_max()
        self.rows.append((top.y, bottom.y))

    def centre(self, row: int) -> int:
        top, bottom = self.rows[row]
        return int((top + bottom) / 2)

    def click(self, x: float, y: float) -> None:
        io = imgui.get_io()
        # Far apart in time, so two clicks on a folder are never a double click.
        io.delta_time = 1.0
        io.add_mouse_pos_event(x, y)
        self.frame()
        for down in (True, False):
            io.add_mouse_button_event(0, down)
            self.frame()
        for _ in range(30):
            self.frame()

    def type_filter(self, text: str) -> None:
        style = imgui.get_style()
        title = imgui.get_font_size() + style.frame_padding.y * 2
        self.click(100, title + style.window_padding.y + 5)
        imgui.get_io().add_input_characters_utf8(text)
        self.settle()


@pytest.fixture
def context() -> Iterator[None]:
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(1000, 800)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    imgui.get_style().item_spacing = imgui.ImVec2(8, 6)
    yield
    imgui.destroy_context()


def _window(
    monkeypatch: pytest.MonkeyPatch,
    *,
    filtered: bool = False,
    columns: bool = False,
    flat: bool = False,
) -> _Window:
    window = _Window(filtered=filtered, columns=columns, flat=flat)
    node_ex, selectable = imgui.tree_node_ex, imgui.selectable

    def spy_node(label: str, flags: int) -> bool:
        opened = node_ex(label, flags)
        window.note_row()
        return opened

    def spy_selectable(label: str, selected: bool) -> tuple[bool, bool]:
        result = selectable(label, selected)
        window.note_row()
        return result

    monkeypatch.setattr(imgui, "tree_node_ex", spy_node)
    monkeypatch.setattr(imgui, "selectable", spy_selectable)
    window.settle()
    return window


_SHAPES = {
    "plain": {},
    "columns": {"columns": True},
    "filtered": {"filtered": True},
    "flat": {"flat": True},
}


@pytest.mark.parametrize("shape", _SHAPES)
@pytest.mark.usefixtures("context")
def test_a_click_at_every_pixel_between_rows_lands_on_a_row(
    monkeypatch: pytest.MonkeyPatch, shape: str
) -> None:
    window = _window(monkeypatch, **_SHAPES[shape])
    top, bottom = window.centre(0), window.centre(_LAST)
    missed = []
    for y in range(top, bottom + 1):
        before = len(window.selected)
        window.click(200, y)
        if len(window.selected) == before:
            missed.append(y)
    assert missed == []


@pytest.mark.usefixtures("context")
def test_a_click_at_every_pixel_of_the_matches_lands_on_a_row(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = _window(monkeypatch, filtered=True)
    window.type_filter("f")
    top, bottom = window.centre(0), window.centre(_LAST)
    missed = []
    for y in range(top, bottom + 1):
        before = len(window.selected)
        window.click(200, y)
        if len(window.selected) == before:
            missed.append(y)
    assert missed == []


@pytest.mark.usefixtures("context")
def test_every_pixel_of_the_arrows_column_toggles_a_folder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = _window(monkeypatch)
    # pkg, its child x, docs, new: the two folders that touch are docs and new.
    top, bottom = window.centre(2), window.centre(3)
    arrow = imgui.get_style().window_padding.x + 6
    missed = []
    for y in range(top, bottom + 1):
        before = len(window.toggled)
        window.click(arrow, y)
        if len(window.toggled) == before:
            missed.append(y)
    assert missed == []


@pytest.mark.parametrize("shape", _SHAPES)
@pytest.mark.usefixtures("context")
def test_rows_stay_a_text_line_apart_and_the_tree_no_taller(
    monkeypatch: pytest.MonkeyPatch, shape: str
) -> None:
    window = _window(monkeypatch, **_SHAPES[shape])
    pitch = imgui.get_font_size() + imgui.get_style().item_spacing.y
    centres = [window.centre(i) for i in range(len(window.rows))]
    assert [b - a for a, b in pairwise(centres)] == [pitch] * (len(centres) - 1)


@pytest.mark.parametrize(
    ("shape", "height"),
    [("plain", (255, 249)), ("columns", (259, 253)), ("flat", (255, 249))],
)
@pytest.mark.usefixtures("context")
def test_the_tree_ends_where_it_did(
    monkeypatch: pytest.MonkeyPatch, shape: str, height: tuple[float, float]
) -> None:
    window = _window(monkeypatch, **_SHAPES[shape])
    assert window.end == height
