"""ImGuiTreeRenderer over real ImGui: a long folder submits only the rows in view.

No ImGui call is mocked. A context, one window and the renderer are driven for
whole frames; a spy on the renderer's per-node paint counts how many nodes a
frame submitted. A 5,000-entry folder must cost the visible rows, not 5,000.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from typing import cast
from unittest.mock import MagicMock

import pytest
from imgui_bundle import imgui

from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory
from punt_lux.display.renderers.imgui.node_open_arbiter import NodeOpenArbiter
from punt_lux.display.renderers.imgui.tree import ImGuiTreeRenderer
from punt_lux.display.replica.table_states import TableStates
from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.wire.model.elements import TreeElement
from punt_lux.wire.model.elements.tree_node import TreeNode
from punt_lux.wire.model.identity import HubId, HubScopedKey
from punt_lux.wire.model.node_selection_interaction import NodeSelected
from punt_lux.wire.model.node_toggle_interaction import NodeToggled

_WINDOW = imgui.ImVec2(500, 400)
_FILES = 5000
_VISIBLE_CEILING = 120


class _Frames:
    """One real ImGui window that paints a tree each frame and counts the rows."""

    def __init__(self, tree: TreeElement, monkeypatch: pytest.MonkeyPatch) -> None:
        self.tree = tree
        self._widget_state = WidgetState(TableStates())
        self.painted: list[str] = []
        self.hints = 0
        paint = ImGuiTreeRenderer._paint_node
        hint = ImGuiTreeRenderer._loading_hint
        painted = self.painted

        def spy(
            renderer: ImGuiTreeRenderer,
            node: TreeNode,
            path: str,
            arbiter: NodeOpenArbiter,
        ) -> None:
            painted.append(node.id)
            paint(renderer, node, path, arbiter)

        def count_hint() -> None:
            self.hints += 1
            hint()

        monkeypatch.setattr(ImGuiTreeRenderer, "_paint_node", spy)
        monkeypatch.setattr(
            ImGuiTreeRenderer, "_loading_hint", staticmethod(count_hint)
        )

    def frame(self, *, scroll_y: float | None = None) -> float:
        """Run one frame; return the seconds the tree's paint took."""
        self.painted.clear()
        imgui.get_io().delta_time = 1 / 60
        imgui.new_frame()
        imgui.set_next_window_pos(imgui.ImVec2(0, 0))
        imgui.set_next_window_size(_WINDOW)
        imgui.begin("files")
        if scroll_y is not None:
            imgui.set_scroll_y(scroll_y)
        factory = MagicMock()
        factory.widget_state = self._widget_state
        factory.popups.scene = HubScopedKey(HubId.stub(), "files")
        renderer = ImGuiTreeRenderer(self.tree, cast("ImGuiRendererFactory", factory))
        started = time.perf_counter()
        renderer._paint_widget()
        elapsed = time.perf_counter() - started
        imgui.end()
        imgui.render()
        return elapsed

    def settle(self) -> None:
        """Run the frames ImGui needs to measure a row and lay the window out."""
        for _ in range(4):
            self.frame()


@pytest.fixture
def imgui_context() -> Iterator[None]:
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(1000, 800)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    yield
    imgui.destroy_context()


def _folder(count: int, *, tall_at: int | None = None) -> tuple[TreeNode, ...]:
    nodes = [TreeNode(label=f"file_{i:05d}.py", id=f"f{i}") for i in range(count)]
    if tall_at is not None:
        nodes[tall_at] = TreeNode(
            label="pkg",
            id=f"f{tall_at}",
            open=True,
            children=(TreeNode(label="a.py", id="pkg/a.py"),),
        )
    return tuple(nodes)


def test_a_5000_file_folder_submits_only_the_visible_rows(
    imgui_context: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    frames = _Frames(TreeElement(id="t", nodes=_folder(_FILES)), monkeypatch)
    frames.settle()
    assert 0 < len(frames.painted) < _VISIBLE_CEILING


def test_scrolling_reaches_the_last_file(
    imgui_context: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    frames = _Frames(TreeElement(id="t", nodes=_folder(_FILES)), monkeypatch)
    frames.settle()
    frames.frame(scroll_y=1e9)
    frames.frame()
    assert f"f{_FILES - 1}" in frames.painted


def test_a_loaded_subfolder_does_not_unclip_its_siblings(
    imgui_context: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    tree = TreeElement(id="t", nodes=_folder(_FILES, tall_at=40))
    frames = _Frames(tree, monkeypatch)
    frames.settle()
    assert len(frames.painted) < _VISIBLE_CEILING


def test_a_loaded_subfolders_children_are_painted_when_it_is_open(
    imgui_context: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    tree = TreeElement(id="t", nodes=_folder(_FILES, tall_at=3))
    frames = _Frames(tree, monkeypatch)
    frames.settle()
    assert "pkg/a.py" in frames.painted


def _folders(count: int, *, unloaded: bool) -> tuple[TreeNode, ...]:
    """``count`` sibling folders, none open: one row each, like files."""
    if unloaded:
        return tuple(
            TreeNode(label=f"d{i}", id=f"d{i}", children_state="unloaded")
            for i in range(count)
        )
    return tuple(
        TreeNode(
            label=f"d{i}",
            id=f"d{i}",
            children=(TreeNode(label="x", id=f"d{i}/x"),),
        )
        for i in range(count)
    )


@pytest.mark.parametrize("unloaded", [True, False], ids=["unloaded", "loaded"])
def test_a_directory_of_closed_folders_is_clipped_too(
    imgui_context: None, monkeypatch: pytest.MonkeyPatch, *, unloaded: bool
) -> None:
    tree = TreeElement(id="t", nodes=_folders(_FILES, unloaded=unloaded))
    frames = _Frames(tree, monkeypatch)
    frames.settle()
    assert 0 < len(frames.painted) < _VISIBLE_CEILING


def test_a_short_folder_is_painted_whole(
    imgui_context: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    frames = _Frames(TreeElement(id="t", nodes=_folder(20)), monkeypatch)
    frames.settle()
    assert len(frames.painted) == 20


def test_an_open_unloaded_folder_shows_the_loading_hint(
    imgui_context: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    nodes = (TreeNode(label="src", id="src", open=True, children_state="unloaded"),)
    frames = _Frames(TreeElement(id="t", nodes=nodes), monkeypatch)
    frames.settle()
    assert frames.hints > 0


def test_a_closed_unloaded_folder_shows_no_hint(
    imgui_context: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    nodes = (TreeNode(label="src", id="src", children_state="unloaded"),)
    frames = _Frames(TreeElement(id="t", nodes=nodes), monkeypatch)
    frames.settle()
    assert frames.hints == 0


def test_an_unloaded_folder_has_no_rows_under_it(
    imgui_context: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    nodes = (TreeNode(label="src", id="src", open=True, children_state="unloaded"),)
    frames = _Frames(TreeElement(id="t", nodes=nodes), monkeypatch)
    frames.settle()
    assert frames.painted == ["src"]


@pytest.mark.slow
def test_a_5000_file_frame_fits_the_frame_budget(
    imgui_context: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    frames = _Frames(TreeElement(id="t", nodes=_folder(_FILES)), monkeypatch)
    frames.settle()
    worst = max(frames.frame() for _ in range(30))
    assert worst < 0.05


def _click(frames: _Frames, x: float, y: float) -> list[str]:
    """Press and release at ``(x, y)``; return the ids of the nodes selected."""
    fired: list[str] = []
    frames.tree.add_handler(NodeSelected, lambda event: fired.append(event.node_id))
    io = imgui.get_io()
    io.add_mouse_pos_event(x, y)
    frames.frame()
    for down in (True, False):
        io.add_mouse_button_event(0, down)
        frames.frame()
    return fired


@pytest.mark.parametrize("branch", [False, True], ids=["leaf", "branch"])
def test_a_click_far_right_of_a_name_selects_the_row(
    imgui_context: None, monkeypatch: pytest.MonkeyPatch, *, branch: bool
) -> None:
    children = (TreeNode(label="b.py", id="a/b.py"),) if branch else ()
    tree = TreeElement(
        id="t",
        selection_mode="single",
        nodes=(TreeNode(label="a", id="a", children=children),),
    )
    frames = _Frames(tree, monkeypatch)
    frames.settle()
    assert _click(frames, _WINDOW.x - 20, _first_row_y()) == ["a"]


def test_a_click_on_the_arrow_still_only_opens(
    imgui_context: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    tree = TreeElement(
        id="t",
        selection_mode="single",
        nodes=(TreeNode(label="a", id="a", children=(TreeNode(label="b", id="b"),)),),
    )
    frames = _Frames(tree, monkeypatch)
    toggled: list[bool] = []
    tree.add_handler(NodeToggled, lambda event: toggled.append(event.open))
    frames.settle()
    arrow_x = imgui.get_style().window_padding.x + 6
    assert _click(frames, arrow_x, _first_row_y()) == []
    assert toggled == [True]


def _first_row_y() -> float:
    """Return the middle of the first row, under the window's title bar."""
    style = imgui.get_style()
    title = imgui.get_font_size() + style.frame_padding.y * 2
    return title + style.window_padding.y + imgui.get_font_size() / 2
