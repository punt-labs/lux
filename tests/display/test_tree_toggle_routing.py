"""A tree toggle reaches, and is noted against, the Hub whose frame painted it.

Two Hubs can show the same scene id and the same tree id. The toggle the user
makes in one Hub's frame must route to that Hub and mark that Hub's hold sent.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, cast
from unittest.mock import MagicMock

import pytest

from punt_lux.display.connection.delivery_report import InteractionOutcome
from punt_lux.display.connection.outbound import Interaction
from punt_lux.display.handoff import Handoff
from punt_lux.display.interaction_delivery import InteractionDelivery
from punt_lux.display.pending_interactions import PendingInteractions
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


class _Rig:
    """Two Hubs holding scene ``main`` with a tree ``t``; the user toggles in B."""

    state_a: WidgetState
    state_b: WidgetState
    delivery: InteractionDelivery
    handoff: Handoff
    pending: PendingInteractions

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        store = WidgetStateStore(PopupLedger())
        self.state_a = store.open(HubScopedKey(_HUB_A, "main"))
        self.state_b = store.open(HubScopedKey(_HUB_B, "main"))
        scenes = MagicMock()
        scenes.widget_state_for.side_effect = self._widget_state_for(store)
        self.handoff = Handoff.detached()
        self.pending = PendingInteractions()
        self.delivery = InteractionDelivery(handoff=self.handoff, scenes=scenes)
        return self

    @property
    def sent_to(self) -> list[str | None]:
        """The Hubs the offered interactions name, oldest first."""
        return [
            i.hub_token
            for i in self.handoff.outbox.drain()
            if isinstance(i, Interaction)
        ]

    def deliver(self, event: RemoteEventHandlerInvocation) -> None:
        """Offer ``event`` to the connection thread, which reports it sent."""
        self.pending.admit([event], now=100.0)
        self.delivery.offer_due(self.pending, 100.0)
        self.delivery.apply_outcomes(
            self.pending, [InteractionOutcome(0, "sent")], 100.0
        )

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
        factory.popups.scene = HubScopedKey(hub, "main")
        ImGuiTreeRenderer(tree, cast("ImGuiRendererFactory", factory))._select(
            tree.nodes[0]
        )
        event = InteractionDelivery.stamped(queued[0], factory.popups.scene)
        self.deliver(event)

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
        factory.popups.scene = HubScopedKey(hub, "main")
        renderer = ImGuiTreeRenderer(tree, cast("ImGuiRendererFactory", factory))
        NodeOpenPending(state, "t").hold("n", is_open=True)
        renderer._toggled(tree.nodes[0], is_open=True)
        # the render loop stamps whatever scene is painting beside the event
        event = InteractionDelivery.stamped(queued[0], factory.popups.scene)
        self.deliver(event)


def _is_ended_by_push(state: WidgetState) -> bool:
    state.reset_session_slots()
    return not NodeOpenPending(state, "t").confirm("n", authoritative=False)


@pytest.mark.parametrize("hub", [_HUB_A, _HUB_B], ids=["a", "b"])
def test_a_toggle_is_offered_to_the_hub_whose_frame_painted_it(hub: HubId) -> None:
    rig = _Rig()
    rig.toggle_in(hub)
    assert rig.sent_to == [hub.wire_token]


@pytest.mark.parametrize("hub", [_HUB_A, _HUB_B], ids=["a", "b"])
def test_a_toggle_marks_the_hold_of_the_hub_whose_frame_painted_it(
    hub: HubId,
) -> None:
    rig = _Rig()
    rig.toggle_in(hub)
    painted = rig.state_a if hub == _HUB_A else rig.state_b
    assert _is_ended_by_push(painted)


@pytest.mark.parametrize("hub", [_HUB_A, _HUB_B], ids=["a", "b"])
def test_a_selection_is_offered_to_the_hub_whose_frame_painted_it(hub: HubId) -> None:
    rig = _Rig()
    rig.select_in(hub)
    assert rig.sent_to == [hub.wire_token]
