"""A tree toggle reaches, and is noted against, the Hub whose frame painted it.

Two Hubs can show the same scene id and the same tree id. The toggle the user
makes in one Hub's frame must route to that Hub and mark that Hub's hold sent.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, cast
from unittest.mock import MagicMock

import pytest

from punt_lux.display.interaction_delivery import InteractionDelivery
from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory
from punt_lux.display.renderers.imgui.tree import ImGuiTreeRenderer
from punt_lux.display.replica import WidgetState
from punt_lux.display.replica.node_open_pending import NodeOpenPending
from punt_lux.display.replica.popup_ledger import PopupLedger
from punt_lux.display.replica.widget_state_store import WidgetStateStore
from punt_lux.wire.model import RemoteEventHandlerInvocation
from punt_lux.wire.model.elements import TreeElement
from punt_lux.wire.model.elements.tree_node import TreeNode
from punt_lux.wire.model.handlers.remote_dispatch import RemoteDispatchGroup
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.identity import HubId
from punt_lux.wire.model.node_selection_interaction import NodeSelected
from punt_lux.wire.model.node_toggle_interaction import NodeToggled

if TYPE_CHECKING:
    from collections.abc import Callable

_HUB_A = HubId("host-a", 1)
_HUB_B = HubId("host-b", 2)
_FD_A = 11
_FD_B = 22


class _Rig:
    """Two Hubs holding scene ``main`` with a tree ``t``; the user toggles in B."""

    state_a: WidgetState
    state_b: WidgetState
    delivery: InteractionDelivery
    sent_to: list[object]

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        store = WidgetStateStore(PopupLedger())
        self.state_a = store.open(HubScopedKey(_HUB_A, "main"))
        self.state_b = store.open(HubScopedKey(_HUB_B, "main"))
        scenes = MagicMock()
        scenes.scene_to_owner = {"main": _FD_A}  # the flattened map keeps one Hub
        scenes.widget_state_for.side_effect = self._widget_state_for(store)
        listener = MagicMock()
        listener.fd_to_client = {_FD_A: "sock-a", _FD_B: "sock-b"}
        listener.fd_for_hub_token.side_effect = {
            _HUB_A.wire_token: _FD_A,
            _HUB_B.wire_token: _FD_B,
        }.get
        self.sent_to = []

        def send(sock: object, _msg: object) -> bool:
            self.sent_to.append(sock)
            return True

        listener.sender.send_to_client.side_effect = send
        self.delivery = InteractionDelivery(
            socket_listener=listener, sender=listener.sender, scenes=scenes
        )
        return self

    @staticmethod
    def _widget_state_for(
        store: WidgetStateStore,
    ) -> Callable[..., WidgetState | None]:
        def lookup(
            scene_id: str,
            _hub: HubId | None = None,
            *,
            hub_token: str | None = None,
        ) -> WidgetState | None:
            if hub_token is not None:
                return store.in_hub(scene_id, hub_token)
            return store.of_scene(scene_id)

        return lookup

    def select_in(self, hub: HubId) -> None:
        """Fire the tree renderer's own selection from hub's frame, deliver it."""
        tree = self._tree()
        queued: list[RemoteEventHandlerInvocation] = []
        tree.add_handler(
            NodeSelected,
            RemoteDispatchGroup(
                handlers=(lambda _event: None,),
                send=queued.append,
                element_id="t",
                action="selected",
                event_kind="node_selected",
            ),
        )
        factory = MagicMock()
        factory.scene = HubScopedKey(hub, "main")
        ImGuiTreeRenderer(tree, cast("ImGuiRendererFactory", factory))._select(
            tree.nodes[0]
        )
        event = InteractionDelivery.stamped(queued[0], "main")
        assert event is not None
        self.delivery.deliver((event,))

    @staticmethod
    def _tree() -> TreeElement:
        return TreeElement(
            id="t",
            nodes=(
                TreeNode(label="b", id="n", children=(TreeNode(label="c", id="n.c"),)),
            ),
        )

    def toggle_in(self, hub: HubId) -> None:
        """Fire the tree renderer's own toggle from ``hub``'s frame and deliver it."""
        state = self.state_a if hub == _HUB_A else self.state_b
        tree = TreeElement(
            id="t",
            nodes=(
                TreeNode(label="b", id="n", children=(TreeNode(label="c", id="n.c"),)),
            ),
        )
        queued: list[RemoteEventHandlerInvocation] = []
        tree.add_handler(
            NodeToggled,
            RemoteDispatchGroup(
                handlers=(lambda _event: None,),
                send=queued.append,
                element_id="t",
                action="toggled",
                event_kind="node_toggled",
            ),
        )
        factory = MagicMock()
        factory.widget_state = state
        factory.scene = HubScopedKey(hub, "main")
        renderer = ImGuiTreeRenderer(tree, cast("ImGuiRendererFactory", factory))
        NodeOpenPending(state, "t").hold("n", is_open=True)
        renderer._toggled(tree.nodes[0], is_open=True)
        # the render loop stamps whatever scene is painting beside the event
        event = InteractionDelivery.stamped(queued[0], "main")
        assert event is not None
        self.delivery.deliver((event,))


def _is_ended_by_push(state: WidgetState) -> bool:
    state.reset_session_slots()
    return not NodeOpenPending(state, "t").confirm("n", authoritative=False)


@pytest.mark.parametrize(
    ("hub", "sock"), [(_HUB_A, "sock-a"), (_HUB_B, "sock-b")], ids=["a", "b"]
)
def test_a_toggle_is_sent_to_the_hub_whose_frame_painted_it(
    hub: HubId, sock: str
) -> None:
    rig = _Rig()
    rig.toggle_in(hub)
    assert rig.sent_to == [sock]


@pytest.mark.parametrize("hub", [_HUB_A, _HUB_B], ids=["a", "b"])
def test_a_toggle_marks_the_hold_of_the_hub_whose_frame_painted_it(
    hub: HubId,
) -> None:
    rig = _Rig()
    rig.toggle_in(hub)
    painted = rig.state_a if hub == _HUB_A else rig.state_b
    assert _is_ended_by_push(painted)


@pytest.mark.parametrize(
    ("hub", "sock"), [(_HUB_A, "sock-a"), (_HUB_B, "sock-b")], ids=["a", "b"]
)
def test_a_selection_is_sent_to_the_hub_whose_frame_painted_it(
    hub: HubId, sock: str
) -> None:
    rig = _Rig()
    rig.select_in(hub)
    assert rig.sent_to == [sock]
