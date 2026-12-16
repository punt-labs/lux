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
from punt_lux.wire.model.elements import TextElement, TreeElement
from punt_lux.wire.model.elements.tree_node import TreeNode
from punt_lux.wire.model.ids import ClientId, ElementId, SceneId
from punt_lux.wire.model.interaction_errors import WrongKindError
from punt_lux.wire.model.messages import message_from_dict, message_to_dict
from punt_lux.wire.model.messages.remote_invocation import RemoteEventHandlerInvocation
from punt_lux.wire.model.node_selection_interaction import NodeSelected
from punt_lux.wire.model.node_toggle_interaction import NodeToggled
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
                {
                    "label": "test_a",
                    "id": "t.a",
                    "children": [{"label": "setup", "id": "t.a.s"}],
                },
                {"label": "test_b", "id": "t.b", "color": "#FF0000"},
            ],
        },
        {
            "label": "docs",
            "id": "d",
            "children": [{"label": "readme", "id": "d.r"}],
        },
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
        assert [(i.event_kind, i.value) for i in sent] == [("node_selected", "t.a")]

    def test_handlers_are_counted_in_the_scene_wire(self) -> None:
        tree = _hub_decode(_RecordingSink(), _SUITE)
        wire = message_to_dict(SceneMessage(id="s1", elements=[tree], frame_id="s1"))
        counts = cast("dict[str, dict[str, int]]", wire["remote_handlers"])
        assert counts["suite"]["node_selected"] == 2  # selection sync + publish
        assert counts["suite"]["node_toggled"] == 1  # open-state sync

    def test_unknown_handler_event_is_rejected(self) -> None:
        raw = {**_SUITE, "handlers": [{"event": "nope", "publish": ["t"]}]}
        with pytest.raises(ValueError, match="node_selected"):
            _hub_decode(_RecordingSink(), raw)

    def test_standalone_decode_accepts_handlers_without_a_publish_bus(self) -> None:
        tree = TreeElement.from_dict(_SUITE)
        assert tree.handler_count(NodeSelected) == 2

    def test_standalone_decode_reports_a_publish_it_cannot_deliver(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        # No bus: the declared publish fails loudly when fired, never silently.
        tree = TreeElement.from_dict(_SUITE)
        tree.fire(_selected("suite", "t.a"))
        assert any(
            r.exc_info and "PublishSink" in str(r.exc_info[1]) for r in caplog.records
        )


# -- Colour is validated at decode, not logged per frame ----------------------


class TestColourValidation:
    @pytest.mark.parametrize("color", ["red", "FF0000", "#FFF", "#GG0000", "##FF0000"])
    def test_a_malformed_node_colour_is_rejected_by_path(self, color: str) -> None:
        raw = [{"label": "a", "children": [{"label": "b", "color": color}]}]
        with pytest.raises(ValueError, match=r"nodes\[0\]\.children\[0\]\.color"):
            TreeNode.decode_all(raw, "nodes")

    @pytest.mark.parametrize("color", ["", "#FF0000", "#ff000080"])
    def test_a_well_formed_node_colour_is_accepted(self, color: str) -> None:
        (node,) = TreeNode.decode_all([{"label": "a", "color": color}], "nodes")
        assert node.color == color

    @pytest.mark.parametrize("color", ["red", "FF0000", "##FF0000", "#F00"])
    def test_a_text_colour_is_not_validated_at_decode(self, color: str) -> None:
        text = TextElement.from_dict(
            {"kind": "text", "id": "t", "content": "x", "color": color}
        )
        assert text.color == color

    def test_a_text_colour_is_not_validated_by_a_patch(self) -> None:
        text = TextElement(id="t", content="x")
        text.apply_patch({"color": "FF0000"})
        assert text.color == "FF0000"

    def test_a_null_text_colour_still_means_the_default(self) -> None:
        text = TextElement(id="t", content="x", color="#FF0000")
        text.apply_patch({"color": None})
        assert text.color == ""


# -- Validation: ids matter when the tree is selectable or publishes ----------


def _tree(**overrides: object) -> TreeElement:
    raw: dict[str, object] = {
        "kind": "tree",
        "id": "t",
        "nodes": [
            {"label": "a", "id": "x", "children": [{"label": "b"}]},
            {"label": "c", "id": "x"},
        ],
        **overrides,
    }
    return TreeElement.from_dict(raw)


class TestIdsMatterWhenSelectableOrPublishing:
    def test_a_selectable_tree_reports_each_node_without_an_id_by_path(self) -> None:
        messages = [e.message for e in _tree(selection_mode="single").validate()]
        assert any("nodes[0].children[0]" in m and "no id" in m for m in messages)

    def test_a_publishing_tree_reports_a_node_without_an_id(self) -> None:
        tree = _tree(handlers=[{"event": "node_selected", "publish": ["t.pick"]}])
        messages = [e.message for e in tree.validate()]
        assert any("nodes[0].children[0]" in m and "no id" in m for m in messages)

    def test_a_publishing_tree_reports_a_duplicate_id(self) -> None:
        tree = _tree(handlers=[{"event": "node_selected", "publish": ["t.pick"]}])
        assert any("duplicate node id 'x'" in e.message for e in tree.validate())

    def test_a_display_only_tree_refuses_a_duplicate_id(self) -> None:
        assert any("duplicate node id 'x'" in e.message for e in _tree().validate())

    def test_a_display_only_tree_needs_no_ids(self) -> None:
        tree = TreeElement.from_dict(
            {"kind": "tree", "id": "t", "nodes": [{"label": "a"}, {"label": "b"}]}
        )
        assert tree.validate() == ()

    def test_a_display_only_tree_may_mix_identified_and_anonymous_nodes(self) -> None:
        tree = TreeElement.from_dict(
            {
                "kind": "tree",
                "id": "t",
                "nodes": [{"label": "a", "id": "a"}, {"label": "b"}],
            }
        )
        assert tree.validate() == ()

    def test_a_valid_selectable_tree_validates_clean(self) -> None:
        tree = TreeElement.from_dict(
            {
                "kind": "tree",
                "id": "t",
                "selection_mode": "single",
                "nodes": [
                    {"label": "a", "id": "a", "children": [{"label": "b", "id": "b"}]}
                ],
            }
        )
        assert tree.validate() == ()


# -- A click racing a re-push -------------------------------------------------


class TestClickRacingARepush:
    def test_a_click_on_a_vanished_node_selects_and_publishes_nothing(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        sink = _RecordingSink()
        tree = _hub_decode(sink, _SUITE)
        with caplog.at_level("INFO"):
            tree.fire(_selected("suite", "gone"))
        assert sink.calls == []
        assert tree.selected_node_ids == frozenset()
        assert any("gone" in r.getMessage() for r in caplog.records)

    def test_a_click_on_a_live_node_still_runs_every_handler(self) -> None:
        sink = _RecordingSink()
        tree = _hub_decode(sink, _SUITE)
        tree.fire(_selected("suite", "d"))
        assert len(sink.calls) == 1
        assert tree.selected_node_ids == frozenset({"d"})


# -- NodeToggled: the Hub owns each branch's open state -----------------------


def _toggled(element_id: str, node_id: str, *, open_: bool) -> NodeToggled:
    return NodeToggled(
        scene_id=_SCENE,
        element_id=ElementId(element_id),
        owner_id=_OWNER,
        node_id=node_id,
        open_=open_,
    )


class TestNodeToggledEvent:
    def test_from_wire_reads_the_node_and_its_state(self) -> None:
        event = NodeToggled.from_wire(
            scene_id=_SCENE,
            element_id=ElementId("e"),
            owner_id=_OWNER,
            value={"node_id": "n1", "open": True},
        )
        assert (event.node_id, event.open, event.kind) == ("n1", True, "node_toggled")

    @pytest.mark.parametrize(
        "value",
        [
            3,
            "n",
            None,
            {"node_id": "n"},
            {"open": True},
            {"node_id": 1, "open": True},
            {"node_id": "n", "open": "yes"},
        ],
    )
    def test_a_malformed_payload_is_rejected(self, value: object) -> None:
        with pytest.raises(WrongKindError):
            NodeToggled.from_wire(
                scene_id=_SCENE,
                element_id=ElementId("e"),
                owner_id=_OWNER,
                value=value,
            )

    def test_wire_value_names_node_and_state(self) -> None:
        wire = _toggled("e", "n1", open_=False).to_wire_value()
        assert wire == {"node_id": "n1", "open": False}

    def test_published_payload(self) -> None:
        assert _toggled("e", "n1", open_=True).to_payload() == {
            "kind": "node_toggled",
            "scene_id": "s1",
            "element_id": "e",
            "node_id": "n1",
            "open": True,
        }


class TestHubOwnsOpenState:
    def test_a_toggle_opens_the_branch_on_the_hub(self) -> None:
        tree = _hub_decode(_RecordingSink(), _SUITE)
        tree.fire(_toggled("suite", "d", open_=True))
        assert next(n for n in tree.nodes if n.id == "d").open

    def test_a_toggle_closes_an_open_branch_on_the_hub(self) -> None:
        tree = _hub_decode(_RecordingSink(), _SUITE)
        tree.fire(_toggled("suite", "t", open_=False))
        assert not next(n for n in tree.nodes if n.id == "t").open

    def test_a_toggle_deep_in_the_tree_leaves_the_rest_alone(self) -> None:
        tree = _hub_decode(_RecordingSink(), _SUITE)
        before = tree.nodes[1]
        tree.fire(_toggled("suite", "t.a", open_=True))
        assert tree.nodes[0].children[0].open
        assert tree.nodes[1] == before

    def test_a_display_only_tree_still_records_the_toggle(self) -> None:
        raw = {**_SUITE, "selection_mode": "none", "id": "x"}
        tree = _hub_decode(_RecordingSink(), raw)
        tree.fire(_toggled("x", "d", open_=True))
        assert next(n for n in tree.nodes if n.id == "d").open

    def test_an_agent_patch_closes_a_branch(self) -> None:
        tree = _hub_decode(_RecordingSink(), _SUITE)
        tree.apply_patch({"nodes": [{"label": "tests", "id": "t", "open": False}]})
        assert not tree.nodes[0].open

    def test_a_toggle_for_a_vanished_node_changes_nothing(self) -> None:
        tree = _hub_decode(_RecordingSink(), _SUITE)
        before = tree.nodes
        tree.fire(_toggled("suite", "gone", open_=True))
        assert tree.nodes == before

    def test_a_toggle_for_a_node_that_is_now_a_leaf_is_refused(self) -> None:
        sink = _RecordingSink()
        raw = {
            **_SUITE,
            "handlers": [{"event": "node_toggled", "publish": ["suite.folder"]}],
        }
        tree = _hub_decode(sink, raw)
        tree.apply_patch({"nodes": [{"label": "tests", "id": "t", "children": []}]})
        before = tree.nodes
        tree.fire(_toggled("suite", "t", open_=True))
        assert tree.nodes == before
        assert sink.calls == []

    def test_a_click_on_a_node_that_is_now_a_leaf_still_selects_it(self) -> None:
        tree = _hub_decode(_RecordingSink(), _SUITE)
        tree.apply_patch({"nodes": [{"label": "tests", "id": "t", "children": []}]})
        tree.fire(_selected("suite", "t"))
        assert tree.selected_node_ids == frozenset({"t"})

    def test_a_declared_toggle_publish_reaches_the_agent(self) -> None:
        sink = _RecordingSink()
        raw = {
            **_SUITE,
            "handlers": [{"event": "node_toggled", "publish": ["suite.folder"]}],
        }
        tree = _hub_decode(sink, raw)
        event = _toggled("suite", "d", open_=True)
        tree.fire(event)
        assert sink.calls == [("suite.folder", dict(event.to_payload()))]

    def test_a_toggle_is_forwarded_by_the_display_copy(self) -> None:
        tree = _hub_decode(_RecordingSink(), _SUITE)
        wire = message_to_dict(SceneMessage(id="s1", elements=[tree], frame_id="s1"))
        restored = message_from_dict(wire)
        assert isinstance(restored, SceneMessage)
        copy = restored.elements[0]
        assert isinstance(copy, TreeElement)
        sent: list[RemoteEventHandlerInvocation] = []
        copy.wrap_handlers_for_remote(sent.append)
        copy.fire(_toggled("suite", "d", open_=True))
        assert [(i.event_kind, i.value) for i in sent] == [
            ("node_toggled", {"node_id": "d", "open": True})
        ]

    def test_scene_inspection_reports_each_nodes_open_state(self) -> None:
        tree = _hub_decode(_RecordingSink(), _SUITE)
        nodes = cast("list[dict[str, object]]", tree.resolved_props()["nodes"])
        assert [n["open"] for n in nodes] == [True, False]
        children = cast("list[dict[str, object]]", nodes[0]["children"])
        assert [c["open"] for c in children] == [False, False]
