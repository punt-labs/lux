"""ImGuiTreeRenderer — open state, selection mark, colour, and the node click.

The painted pixels are Level-6 visual; these mock the ``imgui`` module to pin the
calls that would otherwise silently regress: a branch's ``open`` is applied once,
the Hub's selection reaches the ``selected`` flag, a click on a label fires
``NodeSelected`` and a click on the arrow does not.
"""

from __future__ import annotations

from contextlib import nullcontext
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
from punt_lux.wire.model.node_selection_interaction import NodeSelected
from punt_lux.wire.model.node_toggle_interaction import NodeToggled

_IMGUI = "punt_lux.display.renderers.imgui.tree.imgui"
_SELECTED = imgui.TreeNodeFlags_.selected.value
_LEAF = imgui.TreeNodeFlags_.leaf.value
_ARROW = imgui.TreeNodeFlags_.open_on_arrow.value
_DOUBLE = imgui.TreeNodeFlags_.open_on_double_click.value
_LINES = imgui.TreeNodeFlags_.draw_lines_to_nodes.value


@pytest.fixture(autouse=True)
def _no_following(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep row geometry, following and cut names off ImGui: there is no context."""
    package = "punt_lux.display.renderers.imgui"
    for module in ("tree_follow", "tree_rows"):
        monkeypatch.setattr(f"{package}.{module}.imgui", MagicMock())
    monkeypatch.setattr(f"{package}.tree_rows.ImVec4", MagicMock())
    monkeypatch.setattr(f"{package}.tree_rows.CutText", MagicMock())
    monkeypatch.setattr(f"{package}.tree_rows.RowLook.touching", nullcontext)


def _fake_imgui(*, clicked: bool = False, toggled: bool = False) -> MagicMock:
    fake = MagicMock()
    fake.tree_node_ex.return_value = True
    fake.is_item_clicked.return_value = clicked
    fake.is_item_toggled_open.return_value = toggled
    return fake


def _factory() -> MagicMock:
    factory = MagicMock()
    factory.widget_state = WidgetState(TableStates())
    return factory


def _paint(
    monkeypatch: pytest.MonkeyPatch,
    tree: TreeElement,
    fake: MagicMock,
    factory: MagicMock | None = None,
) -> list[NodeSelected]:
    monkeypatch.setattr(_IMGUI, fake)
    # A row's colour and highlight are pushed by the module that draws its look.
    monkeypatch.setattr("punt_lux.display.renderers.imgui.tree_rows.imgui", fake)
    factory = factory or _factory()
    fired: list[NodeSelected] = []
    tree.add_handler(NodeSelected, fired.append)
    renderer = ImGuiTreeRenderer(tree, cast("ImGuiRendererFactory", factory))
    renderer._paint_widget()
    return fired


def _branch(*, open_: bool = False, color: str = "") -> TreeElement:
    return TreeElement(
        id="t",
        selection_mode="single",
        nodes=(
            TreeNode(
                label="suite",
                id="s",
                open=open_,
                color=color,
                children=(TreeNode(label="case", id="s.c"),),
            ),
        ),
    )


def test_an_open_branch_is_written_open_every_frame(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _fake_imgui()
    _paint(monkeypatch, _branch(open_=True), fake)
    fake.set_next_item_open.assert_called_once_with(
        is_open=True, cond=ImGuiTreeRenderer._ALWAYS
    )


def test_a_closed_branch_is_written_closed_so_the_hub_can_close_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _fake_imgui()
    _paint(monkeypatch, _branch(open_=False), fake)
    fake.set_next_item_open.assert_called_once_with(
        is_open=False, cond=ImGuiTreeRenderer._ALWAYS
    )


def test_a_branch_without_an_id_is_opened_once_and_left_to_the_user(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tree = TreeElement(
        id="t",
        nodes=(TreeNode(label="b", open=True, children=(TreeNode(label="c"),)),),
    )
    fake = _fake_imgui()
    _paint(monkeypatch, tree, fake)
    fake.set_next_item_open.assert_called_once_with(
        is_open=True, cond=ImGuiTreeRenderer._ONCE
    )


def _toggles(
    tree: TreeElement, fake: MagicMock, mp: pytest.MonkeyPatch
) -> list[NodeToggled]:
    mp.setattr(_IMGUI, fake)
    fired: list[NodeToggled] = []
    tree.add_handler(NodeToggled, fired.append)
    ImGuiTreeRenderer(tree, cast("ImGuiRendererFactory", _factory()))._paint_widget()
    return fired


def test_the_user_opening_a_closed_branch_fires_node_toggled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _fake_imgui()  # ImGui reports the branch open; the Hub says closed
    fired = _toggles(_branch(open_=False), fake, monkeypatch)
    assert [(e.node_id, e.open) for e in fired] == [("s", True)]


def test_a_branch_showing_what_the_hub_says_fires_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fired = _toggles(_branch(open_=True), _fake_imgui(), monkeypatch)
    assert fired == []


def test_the_users_toggle_is_held_until_the_hub_answers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(_IMGUI, _fake_imgui())
    factory = _factory()
    tree = _branch(open_=False)
    fired: list[NodeToggled] = []
    tree.add_handler(NodeToggled, fired.append)
    renderer = ImGuiTreeRenderer(tree, cast("ImGuiRendererFactory", factory))
    renderer._paint_widget()  # frame of the click: fires and remembers
    second = _fake_imgui()
    monkeypatch.setattr(_IMGUI, second)
    renderer._paint_widget()  # next frame: asked for what the user chose
    second.set_next_item_open.assert_called_once_with(
        is_open=True, cond=ImGuiTreeRenderer._ALWAYS
    )
    assert len(fired) == 1


def test_branch_opens_on_arrow_or_double_click_with_guide_lines(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _fake_imgui()
    _paint(monkeypatch, _branch(), fake)
    flags = fake.tree_node_ex.call_args_list[0].args[1]
    assert flags & _ARROW
    assert flags & _DOUBLE
    assert flags & _LINES


def test_a_node_without_children_is_a_leaf(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _fake_imgui()
    _paint(monkeypatch, _branch(), fake)
    leaf_flags = fake.tree_node_ex.call_args_list[1].args[1]
    assert leaf_flags & _LEAF


def test_the_hubs_selection_sets_the_selected_flag(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tree = TreeElement(
        id="t",
        selection_mode="single",
        selected_node_ids=frozenset({"s.c"}),
        anchor_node_id="s.c",
        nodes=_branch().nodes,
    )
    fake = _fake_imgui()
    _paint(monkeypatch, tree, fake)
    flags = [call.args[1] for call in fake.tree_node_ex.call_args_list]
    assert [bool(f & _SELECTED) for f in flags] == [False, True]


def test_a_node_colour_is_pushed_around_its_label_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _fake_imgui()
    _paint(monkeypatch, _branch(color="#FF0000"), fake)
    assert fake.push_style_color.call_count == 1
    assert fake.pop_style_color.call_count == 1


def test_an_uncoloured_node_pushes_no_style(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _fake_imgui()
    _paint(monkeypatch, _branch(), fake)
    fake.push_style_color.assert_not_called()


def test_clicking_a_label_fires_node_selected(monkeypatch: pytest.MonkeyPatch) -> None:
    fired = _paint(monkeypatch, _branch(), _fake_imgui(clicked=True))
    assert [event.node_id for event in fired] == ["s", "s.c"]


def test_clicking_the_arrow_toggles_without_selecting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fired = _paint(monkeypatch, _branch(), _fake_imgui(clicked=True, toggled=True))
    assert fired == []


def test_no_click_fires_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _paint(monkeypatch, _branch(), _fake_imgui()) == []


def test_a_node_without_an_id_cannot_be_selected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tree = TreeElement(id="t", nodes=(TreeNode(label="anon"),))
    assert _paint(monkeypatch, tree, _fake_imgui(clicked=True)) == []


def test_a_closed_branch_does_not_paint_or_pop_its_children(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _fake_imgui()
    fake.tree_node_ex.return_value = False
    _paint(monkeypatch, _branch(), fake)
    assert fake.tree_node_ex.call_count == 1
    fake.tree_pop.assert_not_called()


def test_a_leaf_is_never_popped(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _fake_imgui()
    _paint(monkeypatch, _branch(), fake)
    assert fake.tree_pop.call_count == 1  # the branch's, not the leaf's


def test_a_flat_leaf_is_a_selectable_row_that_selects(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tree = TreeElement(
        id="t", flat=True, selection_mode="single", nodes=(TreeNode(label="x", id="x"),)
    )
    fake = _fake_imgui()
    fake.selectable.return_value = (True, True)
    fired = _paint(monkeypatch, tree, fake)
    assert [event.node_id for event in fired] == ["x"]


def test_an_unclicked_flat_leaf_selects_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tree = TreeElement(
        id="t", flat=True, selection_mode="single", nodes=(TreeNode(label="x", id="x"),)
    )
    fake = _fake_imgui()
    fake.selectable.return_value = (False, False)
    assert _paint(monkeypatch, tree, fake) == []


def test_an_id_with_hash_signs_cannot_reach_the_label(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tree = TreeElement(id="t", nodes=(TreeNode(label="shown", id="a##b###c"),))
    fake = _fake_imgui()
    _paint(monkeypatch, tree, fake)
    label = fake.tree_node_ex.call_args_list[0].args[0]
    assert "a##b" not in label
    assert any(
        "a%23%23b%23%23%23c" in call.args[0] for call in fake.push_id.call_args_list
    )


def test_a_flat_leaf_takes_its_nodes_colour(monkeypatch: pytest.MonkeyPatch) -> None:
    tree = TreeElement(
        id="t",
        flat=True,
        nodes=(TreeNode(label="x", id="x", color="#FF0000"),),
    )
    fake = _fake_imgui()
    fake.selectable.return_value = (False, False)
    _paint(monkeypatch, tree, fake)
    assert fake.push_style_color.call_count == 1
    assert fake.pop_style_color.call_count == 1


def test_the_colour_surrounds_the_node_and_nothing_else(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _fake_imgui()
    _paint(monkeypatch, _branch(color="#FF0000"), fake)
    names = [call[0] for call in fake.method_calls]
    push = names.index("push_style_color")
    node = names.index("tree_node_ex")
    pop = names.index("pop_style_color")
    assert push < node < pop
    assert pop < names.index("tree_node_ex", node + 1)


def test_a_flat_branch_is_not_popped(monkeypatch: pytest.MonkeyPatch) -> None:
    tree = TreeElement(id="t", flat=True, nodes=_branch().nodes)
    fake = _fake_imgui()
    fake.selectable.return_value = (False, False)
    _paint(monkeypatch, tree, fake)
    fake.tree_pop.assert_not_called()


def _imgui_scope_id(text: str) -> str:
    """Return what ImGui hashes for ``push_id(text)``: only the text after ``###``."""
    return text.rpartition("###")[2]


def test_siblings_whose_ids_differ_before_a_triple_hash_get_distinct_imgui_ids(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tree = TreeElement(
        id="t",
        nodes=(
            TreeNode(label="left", id="left###case"),
            TreeNode(label="right", id="right###case"),
        ),
    )
    fake = _fake_imgui()
    _paint(monkeypatch, tree, fake)
    pushed = [call.args[0] for call in fake.push_id.call_args_list[1:]]
    assert len({_imgui_scope_id(text) for text in pushed}) == 2


def test_an_id_with_a_triple_hash_still_reaches_the_hub_unchanged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tree = TreeElement(
        id="t",
        selection_mode="single",
        nodes=(TreeNode(label="left", id="left###case"),),
    )
    fake = _fake_imgui(clicked=True)
    fired = _paint(monkeypatch, tree, fake)
    assert [e.node_id for e in fired] == ["left###case"]


def test_branches_whose_ids_look_like_a_path_toggle_independently(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Root "a/id:b" and the "b" nested under "a" must not share a pending slot.
    tree = TreeElement(
        id="t",
        nodes=(
            TreeNode(
                label="a",
                id="a",
                open=True,
                children=(
                    TreeNode(
                        label="nested", id="b", children=(TreeNode(label="x", id="x"),)
                    ),
                ),
            ),
            TreeNode(
                label="other",
                id="a/id:b",
                children=(TreeNode(label="y", id="y"),),
            ),
        ),
    )

    def opens(label: str, _flags: int) -> bool:
        return not label.startswith("other")

    fake = _fake_imgui()
    fake.tree_node_ex.side_effect = opens
    fired: list[NodeToggled] = []
    tree.add_handler(NodeToggled, fired.append)
    factory = _factory()
    monkeypatch.setattr(_IMGUI, fake)
    ImGuiTreeRenderer(tree, cast("ImGuiRendererFactory", factory))._paint_widget()
    second = _fake_imgui()
    second.tree_node_ex.side_effect = opens
    monkeypatch.setattr(_IMGUI, second)
    ImGuiTreeRenderer(tree, cast("ImGuiRendererFactory", factory))._paint_widget()
    asked = [c.kwargs["is_open"] for c in second.set_next_item_open.call_args_list]
    # Hub: "a" open; "nested b" held open by the user's toggle; "a/id:b" closed.
    assert asked == [True, True, False]
    assert [e.node_id for e in fired] == ["b"]
