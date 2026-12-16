"""TreeNodes — the root nodes know their own ids and open flags."""

from __future__ import annotations

import copy

from punt_lux.wire.model.elements.tree_node import TreeNode
from punt_lux.wire.model.elements.tree_nodes import TreeNodes


def _nodes() -> TreeNodes:
    leaf = TreeNode(label="leaf", id="leaf")
    return TreeNodes(
        (
            TreeNode(label="root", id="root", children=(leaf,)),
            TreeNode(label="anonymous"),
        )
    )


class TestTreeNodes:
    def test_ids_collects_across_nodes_and_descendants(self) -> None:
        nodes = TreeNodes(
            (
                TreeNode(label="a", id="n0", children=(TreeNode(label="c", id="n1"),)),
                TreeNode(label="b"),
            )
        )
        assert nodes.ids() == frozenset({"n0", "n1"})

    def test_ids_empty_for_no_nodes(self) -> None:
        assert TreeNodes(()).ids() == frozenset()

    def test_has_finds_a_nested_id(self) -> None:
        assert _nodes().has("leaf")

    def test_has_rejects_an_unknown_and_an_empty_id(self) -> None:
        nodes = _nodes()
        assert not nodes.has("gone")
        assert not nodes.has("")

    def test_ids_skip_nodes_without_one(self) -> None:
        assert _nodes().ids() == frozenset({"root", "leaf"})

    def test_walk_names_each_node_by_decode_path(self) -> None:
        assert [path for path, _ in _nodes().walk()] == [
            "nodes[0]",
            "nodes[0].children[0]",
            "nodes[1]",
        ]

    def test_wire_with_open_sets_only_the_named_node(self) -> None:
        wire = _nodes().wire_with_open("leaf", is_open=True)
        assert wire[0]["children"] == [{"label": "leaf", "id": "leaf", "open": True}]
        assert "open" not in wire[0]


class TestToggleableBranch:
    def test_a_node_with_an_id_and_children_is_a_toggleable_branch(self) -> None:
        child = TreeNode(label="c", id="c")
        assert TreeNode(label="a", id="a", children=(child,)).is_toggleable_branch()

    def test_a_leaf_is_not(self) -> None:
        assert not TreeNode(label="a", id="a").is_toggleable_branch()

    def test_a_node_without_an_id_is_not(self) -> None:
        child = TreeNode(label="c", id="c")
        assert not TreeNode(label="a", children=(child,)).is_toggleable_branch()

    def test_branch_ids_covers_a_nested_branch_and_skips_a_leaf(self) -> None:
        leaf = TreeNode(label="l", id="l")
        inner = TreeNode(label="i", id="i", children=(leaf,))
        outer = TreeNode(label="o", id="o", children=(inner,))
        assert TreeNodes((outer,)).branch_ids == frozenset({"o", "i"})

    def test_branch_ids_reach_a_branch_under_a_collapsed_parent(self) -> None:
        leaf = TreeNode(label="l", id="l")
        inner = TreeNode(label="i", id="i", children=(leaf,))
        outer = TreeNode(label="o", id="o", open=False, children=(inner,))
        assert TreeNodes((outer,)).is_branch("i")

    def test_branch_ids_and_is_branch_apply_the_same_rule(self) -> None:
        nodes = _nodes()
        assert nodes.branch_ids == frozenset({"root"})
        assert nodes.is_branch("root")
        assert not nodes.is_branch("leaf")


class TestCopying:
    def test_a_deep_copy_keeps_the_nodes(self) -> None:
        nodes = _nodes()
        copied = copy.deepcopy(nodes)
        assert copied.roots == nodes.roots
