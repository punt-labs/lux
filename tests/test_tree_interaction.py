"""Tree open state, node colour, and the node-selected event (D21, DES-046).

A node carries ``open`` (starts expanded) and ``color``. A click on a node fires
``NodeSelected`` down the two-tier path: the Display's copy forwards a
``RemoteEventHandlerInvocation``, the Hub's copy mirrors the selection and runs
any wire-declared ``publish`` handler, so an agent subscribed to the topic
receives the node id.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import cast

import pytest

from punt_lux.wire.model import SceneMessage
from punt_lux.wire.model.element_factory import JsonElementFactory
from punt_lux.wire.model.elements import TreeElement
from punt_lux.wire.model.elements.tree_node import TreeNode
from punt_lux.wire.model.ids import ClientId, ElementId, SceneId
from punt_lux.wire.model.interaction_errors import WrongKindError
from punt_lux.wire.model.messages import message_from_dict, message_to_dict
from punt_lux.wire.model.messages.remote_invocation import RemoteEventHandlerInvocation
from punt_lux.wire.model.node_selection_interaction import NodeSelected
from punt_lux.wire.model.renderers.raising import RaisingRendererFactory

_SCENE = SceneId("s1")
_OWNER = ClientId("owner")


class _RecordingSink:
    """A ``PublishSink`` that records every ``(topic, payload)`` it is handed."""

    __slots__ = ("calls",)

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, object]]] = []

    def __call__(self, topic: str, payload: Mapping[str, object]) -> None:
        self.calls.append((topic, dict(payload)))


def _noop_emit(_msg: object) -> None:
    """Module-level so the element stays copyable."""


def _selected(element_id: str, node_id: str) -> NodeSelected:
    return NodeSelected(
        scene_id=_SCENE,
        element_id=ElementId(element_id),
        owner_id=_OWNER,
        node_id=node_id,
    )


def _hub_decode(sink: _RecordingSink, raw: dict[str, object]) -> TreeElement:
    factory = JsonElementFactory(
        renderer_factory=RaisingRendererFactory(),
        emit=_noop_emit,
        publish_sink=sink,
    )
    tree = factory.decode(raw)
    assert isinstance(tree, TreeElement)
    return tree


_SUITE: dict[str, object] = {
    "kind": "tree",
    "id": "suite",
    "selection_mode": "single",
    "handlers": [{"event": "node_selected", "publish": ["suite.node"]}],
    "nodes": [
        {
            "label": "tests",
            "id": "t",
            "open": True,
            "children": [
                {"label": "test_a", "id": "t.a"},
                {"label": "test_b", "id": "t.b", "color": "#FF0000"},
            ],
        },
        {"label": "docs", "id": "d"},
    ],
}


# -- Node fields --------------------------------------------------------------


class TestNodeFields:
    def test_open_and_color_default_to_closed_and_uncoloured(self) -> None:
        node = TreeNode(label="n")
        assert (node.open, node.color) == (False, "")

    def test_open_and_color_roundtrip_through_the_wire(self) -> None:
        node = TreeNode(label="n", id="x", open=True, color="#FF0000")
        restored = TreeNode.decode_all([TreeNode.to_dict(node)], "nodes")
        assert restored == (node,)

    def test_defaults_are_omitted_from_the_wire(self) -> None:
        assert TreeNode.to_dict(TreeNode(label="n")) == {"label": "n"}

    def test_open_must_be_a_bool(self) -> None:
        with pytest.raises(ValueError, match="open"):
            TreeNode.decode_all([{"label": "n", "open": "yes"}], "nodes")

    def test_color_must_be_a_string(self) -> None:
        with pytest.raises(ValueError, match="color"):
            TreeNode.decode_all([{"label": "n", "color": 3}], "nodes")

    def test_nested_open_and_color_survive_the_element_roundtrip(self) -> None:
        tree = TreeElement.from_dict(
            {
                "kind": "tree",
                "id": "t",
                "nodes": [
                    {
                        "label": "a",
                        "open": True,
                        "children": [{"label": "b", "color": "#00FF00"}],
                    }
                ],
            }
        )
        again = TreeElement.from_dict(tree.to_dict())
        assert again.nodes[0].open
        assert again.nodes[0].children[0].color == "#00FF00"

    def test_resolved_props_report_open_and_color(self) -> None:
        tree = TreeElement(
            id="t", nodes=(TreeNode(label="a", open=True, color="#FF0000"),)
        )
        nodes = cast("list[dict[str, object]]", tree.resolved_props()["nodes"])
        assert nodes[0]["open"] is True
        assert nodes[0]["color"] == "#FF0000"


# -- The event ----------------------------------------------------------------


class TestNodeSelectedEvent:
    def test_from_wire_reads_the_node_id(self) -> None:
        event = NodeSelected.from_wire(
            scene_id=_SCENE, element_id=ElementId("e"), owner_id=_OWNER, value="n1"
        )
        assert event.node_id == "n1"
        assert event.kind == "node_selected"

    @pytest.mark.parametrize("value", [3, None, ["n"], {"node_id": "n"}])
    def test_non_string_payload_is_rejected(self, value: object) -> None:
        with pytest.raises(WrongKindError):
            NodeSelected.from_wire(
                scene_id=_SCENE,
                element_id=ElementId("e"),
                owner_id=_OWNER,
                value=value,
            )

    def test_wire_value_is_the_node_id(self) -> None:
        assert _selected("e", "n1").to_wire_value() == "n1"

    def test_published_payload_names_the_node(self) -> None:
        payload = _selected("e", "n1").to_payload()
        assert payload["node_id"] == "n1"
        assert payload["kind"] == "node_selected"


# -- Dispatch: Display forwards, Hub runs the real handler --------------------


class TestTwoTierDispatch:
    def test_hub_click_publishes_the_node_to_the_agent(self) -> None:
        sink = _RecordingSink()
        tree = _hub_decode(sink, _SUITE)
        event = _selected("suite", "t.b")
        tree.fire(event)
        assert sink.calls == [("suite.node", dict(event.to_payload()))]

    def test_hub_click_marks_the_node_selected(self) -> None:
        tree = _hub_decode(_RecordingSink(), _SUITE)
        tree.fire(_selected("suite", "t.b"))
        assert tree.selected_node_ids == frozenset({"t.b"})
        assert tree.anchor_node_id == "t.b"

    def test_a_display_only_tree_does_not_move_its_selection(self) -> None:
        tree = _hub_decode(
            _RecordingSink(), {**_SUITE, "selection_mode": "none", "id": "x"}
        )
        tree.fire(_selected("x", "t.b"))
        assert tree.selected_node_ids == frozenset()

    def test_display_copy_forwards_the_click_to_the_hub(self) -> None:
        sink = _RecordingSink()
        tree = _hub_decode(sink, _SUITE)
        wire = message_to_dict(SceneMessage(id="s1", elements=[tree], frame_id="s1"))
        restored = message_from_dict(wire)
        assert isinstance(restored, SceneMessage)
        display_copy = restored.elements[0]
        assert isinstance(display_copy, TreeElement)
        sent: list[RemoteEventHandlerInvocation] = []
        display_copy.wrap_handlers_for_remote(sent.append)

        display_copy.fire(_selected("suite", "t.a"))

        assert sink.calls == []
        assert [i.event_kind for i in sent] == ["node_selected"]

    def test_handlers_are_counted_in_the_scene_wire(self) -> None:
        tree = _hub_decode(_RecordingSink(), _SUITE)
        wire = message_to_dict(SceneMessage(id="s1", elements=[tree], frame_id="s1"))
        counts = cast("dict[str, dict[str, int]]", wire["remote_handlers"])
        assert counts["suite"]["node_selected"] == 2  # selection sync + publish

    def test_unknown_handler_event_is_rejected(self) -> None:
        raw = {**_SUITE, "handlers": [{"event": "nope", "publish": ["t"]}]}
        with pytest.raises(ValueError, match="node_selected"):
            _hub_decode(_RecordingSink(), raw)

    def test_standalone_decode_accepts_handlers_without_a_publish_bus(self) -> None:
        tree = TreeElement.from_dict(
            {k: v for k, v in _SUITE.items() if k != "handlers"}
        )
        assert tree.selection_mode == "single"
