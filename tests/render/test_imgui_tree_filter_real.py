"""The tree's filter over real ImGui: type, Enter, Escape, and a re-sent tree."""

from __future__ import annotations

import sys
import time
from collections.abc import Iterator
from typing import cast
from unittest.mock import MagicMock

import pytest
from imgui_bundle import imgui

from punt_lux.display.live_context import LiveContext
from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory
from punt_lux.display.renderers.imgui.tree import ImGuiTreeRenderer
from punt_lux.display.renderers.imgui.tree_filter import TreeFilter
from punt_lux.display.renderers.imgui.tree_rows import TreeRows
from punt_lux.display.replica.table_states import TableStates
from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.wire.model.elements import TreeElement
from punt_lux.wire.model.elements.tree_node import TreeNode
from punt_lux.wire.model.identity import HubId, HubScopedKey
from punt_lux.wire.model.node_selection_interaction import NodeSelected


def _nodes() -> tuple[TreeNode, ...]:
    tests = TreeNode(
        label="tests",
        id="n1",
        children=(TreeNode(label="test_split_pane.py", id="n2"),),
    )
    src = TreeNode(
        label="src",
        id="n3",
        children=(TreeNode(label="split_pane.py", id="n4"),),
    )
    return (tests, src, TreeNode(label="README.md", id="n5"))


_DEEP = "packages/punt-lux-files/src/punt_lux_files/applets/browsing"


class _Box:
    """One real window painting a filtered tree, with a keyboard."""

    def __init__(self) -> None:
        self.width = 500.0
        self._state = WidgetState(TableStates())
        self.selected: list[str] = []
        # Another frame, or a popup, taking the keyboard from the tree.
        self.elsewhere: str = ""
        self.send()

    def send(self, *, selected: str = "") -> None:
        """Replace the tree, as a program sending the scene again does."""
        self.tree = TreeElement(
            id="t",
            filter=True,
            selection_mode="single",
            selected_node_ids=frozenset({selected} if selected else ()),
            nodes=_nodes(),
        )
        self.tree.add_handler(
            NodeSelected, lambda event: self.selected.append(event.node_id)
        )

    def frame(self, *, focus: bool = False) -> None:
        imgui.get_io().delta_time = 1 / 60
        imgui.new_frame()
        imgui.set_next_window_pos(imgui.ImVec2(0, 0))
        imgui.set_next_window_size(imgui.ImVec2(self.width, 400))
        imgui.begin("files")
        if focus:
            # The box is the next widget submitted.
            imgui.set_keyboard_focus_here()
        factory = MagicMock()
        factory.widget_state = self._state
        factory.popups.scene = HubScopedKey(HubId.stub(), "files")
        renderer = ImGuiTreeRenderer(self.tree, cast("ImGuiRendererFactory", factory))
        renderer._paint_widget()
        imgui.end()
        self._paint_elsewhere()
        imgui.render()

    def _paint_elsewhere(self) -> None:
        if not self.elsewhere:
            return
        imgui.set_next_window_pos(imgui.ImVec2(600, 0))
        imgui.begin("other")
        if self.elsewhere == "frame":
            imgui.set_window_focus()
        elif not imgui.is_popup_open("menu"):
            imgui.open_popup("menu")
        if imgui.begin_popup("menu"):
            imgui.text("item")
            imgui.end_popup()
        imgui.end()

    def type(self, text: str) -> None:
        self.frame(focus=True)
        self.frame()
        imgui.get_io().add_input_characters_utf8(text)
        self.frame()
        self.frame()

    def press(self, key: imgui.Key) -> None:
        for down in (True, False):
            imgui.get_io().add_key_event(key, down)
            self.frame()
        self.frame()

    @property
    def filter(self) -> TreeFilter:
        return TreeFilter.of(self._state, "t")


@pytest.fixture
def box() -> Iterator[_Box]:
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(1000, 800)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    made = _Box()
    for _ in range(3):
        made.frame()
    yield made
    imgui.destroy_context()


def test_every_word_must_be_in_the_path_whatever_the_case() -> None:
    found = TreeRows(_nodes()).matching("SPLIT test")
    assert [(row.node.label, row.folder) for row in found] == [
        ("test_split_pane.py", "tests")
    ]


def test_folders_are_not_listed() -> None:
    assert [r.node.id for r in TreeRows(_nodes()).matching("s")] == ["n2", "n4"]


def test_a_file_named_exactly_what_was_typed_comes_first_shallowest_first() -> None:
    def leaf(label: str) -> TreeNode:
        return TreeNode(label=label, id=label)

    deep = TreeNode(label="b", id="b", children=(leaf("README.md"),))
    a = TreeNode(
        label="a",
        id="a",
        children=(leaf("OLD_README.md"), TreeNode(label="z", id="z", children=(deep,))),
    )
    docs = TreeNode(label="docs", id="docs", children=(leaf("readme.md"),))
    roots = (a, docs, leaf("README.md"))
    found = TreeRows(roots).matching(" readme.md ")
    assert [(row.folder, row.node.label) for row in found] == [
        ("", "README.md"),
        ("docs", "readme.md"),
        ("a/z/b", "README.md"),
        ("a", "OLD_README.md"),
    ]


def test_enter_selects_the_first_match(box: _Box) -> None:
    box.type("split pane")
    box.press(imgui.Key.enter)
    assert box.selected == ["n2"]


def test_enter_with_no_match_selects_nothing(box: _Box) -> None:
    box.type("zzz")
    box.press(imgui.Key.enter)
    assert box.selected == []


def test_escape_empties_the_box(box: _Box) -> None:
    box.type("split")
    assert box.filter.filtering
    box.press(imgui.Key.escape)
    assert not box.filter.filtering


def test_a_resent_tree_keeps_the_text_and_the_focus(box: _Box) -> None:
    box.type("spl")
    box.send()
    box.frame()
    imgui.get_io().add_input_characters_utf8("it test")
    box.frame()
    box.frame()
    box.press(imgui.Key.enter)
    assert box.selected == ["n2"]


def test_escape_empties_the_box_after_enter_took_the_keyboard_away(box: _Box) -> None:
    box.type("split")
    box.press(imgui.Key.enter)
    box.press(imgui.Key.escape)
    assert not box.filter.filtering


@pytest.mark.parametrize("elsewhere", ["frame", "popup"])
def test_escape_meant_for_something_else_keeps_the_text(
    box: _Box, elsewhere: str
) -> None:
    box.type("split")
    box.press(imgui.Key.enter)
    box.elsewhere = elsewhere
    box.frame()
    box.frame()
    box.press(imgui.Key.escape)
    assert box.filter.filtering


def test_no_match_is_said_for_any_kind_of_tree(
    box: _Box, monkeypatch: pytest.MonkeyPatch
) -> None:
    said: list[str] = []
    monkeypatch.setattr(imgui, "text_disabled", said.append)
    box.type("zzz")
    assert said[-1] == "No matches."


def _lit(monkeypatch: pytest.MonkeyPatch, call: str) -> dict[str, list[float]]:
    """Record the header colour in force at each ``imgui.<call>``, by its label."""
    seen: dict[str, list[float]] = {}
    real = getattr(imgui, call)
    order = iter(range(1000))

    def spy(label: str, *args: object) -> object:
        for colour in (imgui.Col_.header, imgui.Col_.header_hovered):
            rgba = imgui.get_style_color_vec4(colour.value)
            seen.setdefault(f"{next(order)}", []).extend(
                (rgba.x, rgba.y, rgba.z, rgba.w)
            )
        return real(label, *args)

    monkeypatch.setattr(imgui, call, spy)
    return seen


def test_only_the_selected_row_is_lit_in_the_link_colour(
    box: _Box, monkeypatch: pytest.MonkeyPatch
) -> None:
    box.send(selected="n5")
    link = imgui.get_style_color_vec4(imgui.Col_.text_link.value)
    tinted = [link.x, link.y, link.z, 0.22]
    seen = _lit(monkeypatch, "tree_node_ex")
    box.frame()
    lit = [values == pytest.approx(tinted) for values in seen.values()]
    # Two colours a row; the closed tree shows tests, src and README.md.
    assert lit == [False, False, False, False, True, True]


def test_the_selected_match_is_lit_too(
    box: _Box, monkeypatch: pytest.MonkeyPatch
) -> None:
    box.send(selected="n4")
    link = imgui.get_style_color_vec4(imgui.Col_.text_link.value)
    tinted = [link.x, link.y, link.z, 0.22]
    box.type("split")
    seen = _lit(monkeypatch, "selectable")
    box.frame()
    lit = [values == pytest.approx(tinted) for values in seen.values()]
    assert lit == [False, False, True, True]


def _deep() -> tuple[TreeNode, ...]:
    leaf = TreeNode(label="browser_frame.py", id="d1")
    return (TreeNode(label=_DEEP, id="d0", children=(leaf,)),)


def _narrow_list(box: _Box, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Filter a deep file in a narrow tree and return the folders drawn."""
    monkeypatch.setattr(sys.modules[__name__], "_nodes", _deep)
    box.send()
    box.width = 260.0
    box.type("browser")
    drawn: list[str] = []
    real = imgui.text_disabled

    def spy(text: str) -> None:
        drawn.append(text)
        real(text)

    monkeypatch.setattr(imgui, "text_disabled", spy)
    box.frame()
    return drawn


def _matches_window() -> imgui.internal.Window:
    return next(
        w for w in LiveContext().windows if "##matches" in w.name and w.was_active
    )


def test_a_long_folder_is_shortened_and_never_scrolls_sideways(
    box: _Box, monkeypatch: pytest.MonkeyPatch
) -> None:
    [folder] = _narrow_list(box, monkeypatch)
    matches = _matches_window()
    assert folder.startswith("\u2026")
    assert _DEEP.endswith(folder[1:])
    assert (matches.scroll_max.x, matches.scrollbar_x) == (0.0, False)
    name = imgui.calc_text_size("browser_frame.py").x
    end = name + imgui.get_style().item_spacing.x + imgui.calc_text_size(folder).x
    assert end <= matches.work_rect.max.x - matches.work_rect.min.x


@pytest.mark.parametrize(("width", "told"), [(260.0, True), (900.0, False)])
def test_hovering_a_shortened_match_tells_its_whole_path(
    box: _Box, monkeypatch: pytest.MonkeyPatch, width: float, told: bool
) -> None:
    _narrow_list(box, monkeypatch)
    box.width = width
    said: list[str] = []
    monkeypatch.setattr(imgui, "text_unformatted", said.append)
    box.frame()
    start = _matches_window().dc.cursor_start_pos
    imgui.get_io().add_mouse_pos_event(start.x + 20, start.y + 6)
    for _ in range(60):
        box.frame()
    assert (f"{_DEEP}/browser_frame.py" in said) is told


_LONG_NAME = "a_file_with_an_exceptionally_long_descriptive_name.py"


def _hover_row_one(box: _Box, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Hover the first tree row and return what was told."""
    said: list[str] = []
    monkeypatch.setattr(imgui, "text_unformatted", said.append)
    box.frame()
    window = next(
        w for w in LiveContext().windows if "##tree" in w.name and w.was_active
    )
    start = window.dc.cursor_start_pos
    imgui.get_io().add_mouse_pos_event(start.x + 40, start.y + 6)
    for _ in range(60):
        box.frame()
    return said


@pytest.mark.parametrize(("width", "told"), [(260.0, True), (900.0, False)])
def test_hovering_a_cut_tree_name_tells_it_whole(
    box: _Box, monkeypatch: pytest.MonkeyPatch, width: float, told: bool
) -> None:
    leaf = TreeNode(label=_LONG_NAME, id="long")
    monkeypatch.setattr(sys.modules[__name__], "_nodes", lambda: (leaf,))
    box.send()
    box.width = width
    assert (_LONG_NAME in _hover_row_one(box, monkeypatch)) is told


def test_an_unfiltered_window_tree_tells_a_cut_name_too(
    box: _Box, monkeypatch: pytest.MonkeyPatch
) -> None:
    said: list[str] = []
    monkeypatch.setattr(imgui, "text_unformatted", said.append)
    box.tree = TreeElement(id="t", nodes=(TreeNode(label=_LONG_NAME, id="long"),))
    box.width = 200.0
    box.frame()
    imgui.get_io().add_mouse_pos_event(60, 33)
    for _ in range(60):
        box.frame()
    assert _LONG_NAME in said


def test_clicking_an_open_folder_still_loading_selects_it(
    box: _Box, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = TreeNode(label="docs", id="f", open=True, children_state="unloaded")
    monkeypatch.setattr(sys.modules[__name__], "_nodes", lambda: (folder,))
    box.send()
    box.frame()
    window = next(
        w for w in LiveContext().windows if "##tree" in w.name and w.was_active
    )
    start = window.dc.cursor_start_pos
    imgui.get_io().add_mouse_pos_event(start.x + 40, start.y + 6)
    box.frame()
    for down in (True, False):
        imgui.get_io().add_mouse_button_event(0, down)
        box.frame()
    box.frame()
    assert box.selected == ["f"]


@pytest.mark.slow
def test_5000_files_filter_in_under_2_ms_a_keystroke() -> None:
    folders = tuple(
        TreeNode(
            label=f"package_{d:02d}",
            children=tuple(
                TreeNode(label=f"module_{d:02d}_{i:03d}.py") for i in range(100)
            ),
        )
        for d in range(50)
    )
    rows = TreeRows(folders)
    worst = 0.0
    typed = "package_4 module 07.py"
    for end in range(1, len(typed) + 1):
        best = float("inf")
        for _ in range(5):
            rows.matching("")
            started = time.perf_counter()
            rows.matching(typed[:end])
            best = min(best, time.perf_counter() - started)
        worst = max(worst, best)
    print(f"worst keystroke {worst * 1000:.2f} ms")
    assert worst < 0.002
