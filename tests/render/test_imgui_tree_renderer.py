"""ImGuiTreeRenderer — open state, selection mark, colour, and the node click.

The painted pixels are Level-6 visual; these mock the ``imgui`` module to pin the
calls that would otherwise silently regress: a branch's ``open`` is applied once,
the Hub's selection reaches the ``selected`` flag, a click on a label fires
``NodeSelected`` and a click on the arrow does not.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock

from imgui_bundle import imgui

from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory
from punt_lux.display.renderers.imgui.tree import ImGuiTreeRenderer
from punt_lux.wire.model.elements import TreeElement
from punt_lux.wire.model.elements.tree_node import TreeNode
from punt_lux.wire.model.node_selection_interaction import NodeSelected

if TYPE_CHECKING:
    import pytest

_IMGUI = "punt_lux.display.renderers.imgui.tree.imgui"
_SELECTED = imgui.TreeNodeFlags_.selected.value
_LEAF = imgui.TreeNodeFlags_.leaf.value
_ARROW = imgui.TreeNodeFlags_.open_on_arrow.value
_DOUBLE = imgui.TreeNodeFlags_.open_on_double_click.value
_LINES = imgui.TreeNodeFlags_.draw_lines_to_nodes.value


def _fake_imgui(*, clicked: bool = False, toggled: bool = False) -> MagicMock:
    fake = MagicMock()
    fake.tree_node_ex.return_value = True
    fake.is_item_clicked.return_value = clicked
    fake.is_item_toggled_open.return_value = toggled
    return fake


def _paint(
    monkeypatch: pytest.MonkeyPatch, tree: TreeElement, fake: MagicMock
) -> list[NodeSelected]:
    monkeypatch.setattr(_IMGUI, fake)
    fired: list[NodeSelected] = []
    tree.add_handler(NodeSelected, fired.append)
    renderer = ImGuiTreeRenderer(tree, cast("ImGuiRendererFactory", MagicMock()))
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


def test_open_branch_is_opened_once(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _fake_imgui()
    _paint(monkeypatch, _branch(open_=True), fake)
    fake.set_next_item_open.assert_called_once_with(
        is_open=True, cond=imgui.Cond_.once.value
    )


def test_closed_branch_leaves_the_open_state_to_the_user(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _fake_imgui()
    _paint(monkeypatch, _branch(open_=False), fake)
    fake.set_next_item_open.assert_not_called()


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
