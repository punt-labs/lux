"""Lazy tree folders: a node whose children the agent has not sent yet.

An ``unloaded`` node is a folder the Display draws with an arrow. Opening it
reaches the agent as the tree's node-toggled event; the agent answers by
patching the tree's ``nodes`` with that folder's children (``loaded``). The
Display never reads a file (DES-004): every listing arrives from the agent.
"""

from __future__ import annotations

import pytest

from punt_lux.wire.model.elements import TreeElement
from punt_lux.wire.model.elements.tree_node import TreeNode

_FILES: dict[str, object] = {
    "kind": "tree",
    "id": "files",
    "selection_mode": "single",
    "nodes": [
        {"label": "src", "id": "src", "children_state": "unloaded"},
        {"label": "README.md", "id": "README.md"},
    ],
}


class TestChildrenState:
    def test_a_node_is_loaded_by_default(self) -> None:
        assert TreeNode(label="n").children_state == "loaded"

    def test_unloaded_roundtrips_through_the_wire(self) -> None:
        node = TreeNode(label="src", id="src", children_state="unloaded")
        assert TreeNode.decode_all([TreeNode.to_dict(node)], "nodes") == (node,)

    def test_loaded_is_omitted_from_the_wire(self) -> None:
        assert "children_state" not in TreeNode.to_dict(TreeNode(label="n"))

    def test_unloaded_is_written_to_the_wire(self) -> None:
        node = TreeNode(label="src", id="src", children_state="unloaded")
        assert TreeNode.to_dict(node)["children_state"] == "unloaded"

    def test_an_unknown_state_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="children_state"):
            TreeNode.decode_all([{"label": "n", "children_state": "half"}], "nodes")

    def test_a_non_string_state_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="children_state"):
            TreeNode.decode_all([{"label": "n", "children_state": 1}], "nodes")

    def test_an_unloaded_node_needs_an_id_to_be_asked_about(self) -> None:
        with pytest.raises(ValueError, match="id"):
            TreeNode.decode_all([{"label": "n", "children_state": "unloaded"}], "nodes")

    def test_an_unloaded_node_cannot_carry_children(self) -> None:
        raw = {
            "label": "n",
            "id": "n",
            "children_state": "unloaded",
            "children": [{"label": "c"}],
        }
        with pytest.raises(ValueError, match="children"):
            TreeNode.decode_all([raw], "nodes")

    def test_a_failed_listing_is_answered_loaded_with_one_red_row(self) -> None:
        raw = {
            "label": "src",
            "id": "src",
            "open": True,
            "children": [
                {"label": "cannot list: denied", "id": "src/!", "color": "#FF5555"}
            ],
        }
        (node,) = TreeNode.decode_all([raw], "nodes")
        assert (node.children_state, node.children[0].color) == ("loaded", "#FF5555")

    def test_the_constructor_enforces_the_same_rules(self) -> None:
        with pytest.raises(ValueError, match="id"):
            TreeNode(label="n", children_state="unloaded")

    def test_resolved_props_report_the_state(self) -> None:
        tree = TreeElement.from_dict(_FILES)
        nodes = tree.resolved_props()["nodes"]
        assert isinstance(nodes, list)
        assert nodes[0]["children_state"] == "unloaded"


class TestAnsweringAFolder:
    def test_a_patch_loads_the_folders_children(self) -> None:
        tree = TreeElement.from_dict(_FILES)
        tree.apply_patch(
            {
                "nodes": [
                    {
                        "label": "src",
                        "id": "src",
                        "children": [{"label": "a.py", "id": "src/a.py"}],
                    },
                    {"label": "README.md", "id": "README.md"},
                ]
            }
        )
        assert tree.nodes[0].children_state == "loaded"
        assert [c.id for c in tree.nodes[0].children] == ["src/a.py"]

    def test_an_empty_answer_is_a_loaded_empty_folder(self) -> None:
        tree = TreeElement.from_dict(_FILES)
        tree.apply_patch(
            {
                "nodes": [
                    {"label": "src", "id": "src"},
                    {"label": "README.md", "id": "README.md"},
                ]
            }
        )
        assert tree.nodes[0].children_state == "loaded"
        assert tree.nodes[0].children == ()

    def test_an_answer_keeps_the_selection(self) -> None:
        tree = TreeElement.from_dict({**_FILES, "selected_node_ids": ["README.md"]})
        tree.apply_patch(
            {
                "nodes": [
                    {
                        "label": "src",
                        "id": "src",
                        "children": [{"label": "a", "id": "src/a"}],
                    },
                    {"label": "README.md", "id": "README.md"},
                ]
            }
        )
        assert tree.selected_node_ids == frozenset({"README.md"})
