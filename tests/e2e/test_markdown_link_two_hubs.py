"""A markdown link click is offered to the Hub whose frame painted the block.

Two Hubs can show the same scene id. The click the user makes in one Hub's frame
crosses the real Display delivery addressed to that Hub, not whichever Hub the
flattened scene-owner map holds; the connection thread routes it by that token.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from punt_lux.display.connection.outbound import Interaction
from punt_lux.display.handoff import Handoff
from punt_lux.display.interaction_delivery import InteractionDelivery
from punt_lux.display.markdown_links import MarkdownLinks
from punt_lux.display.pending_interactions import PendingInteractions
from punt_lux.wire.model import RemoteEventHandlerInvocation
from punt_lux.wire.model.elements.markdown import MarkdownElement
from punt_lux.wire.model.handlers.remote_dispatch import RemoteDispatchGroup
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.identity import HubId
from punt_lux.wire.model.link_interaction import LinkClicked

pytestmark = pytest.mark.integration

_HUB_A = HubId("host-a", 1)
_HUB_B = HubId("host-b", 2)
_HREF = "docs/README.md"


def _click_in(
    hub: HubId,
) -> tuple[list[str | None], list[RemoteEventHandlerInvocation]]:
    """Click ``_HREF`` in a block painted by ``hub``; return offer tokens and clicks."""
    scenes = MagicMock()
    handoff = Handoff.detached()
    delivery = InteractionDelivery(handoff=handoff, scenes=scenes)
    queued: list[RemoteEventHandlerInvocation] = []
    doc = MarkdownElement(id="doc", content=f"[readme]({_HREF})")
    doc.add_handler(
        LinkClicked,
        RemoteDispatchGroup(
            handlers=(lambda _event: None,),
            send=queued.append,
            element_id="doc",
            action="link",
            event_kind="link_clicked",
        ),
    )
    links = MarkdownLinks.detached()
    scene = HubScopedKey(hub, "main")
    with links.painting(doc, scene):
        links.open_link(_HREF)
    pending = PendingInteractions()
    pending.admit([InteractionDelivery.stamped(ev, scene) for ev in queued], now=1.0)
    delivery.offer_due(pending, now=1.0)
    offered = [
        i.hub_token for i in handoff.outbox.drain() if isinstance(i, Interaction)
    ]
    return offered, queued


@pytest.mark.parametrize("hub", [_HUB_A, _HUB_B], ids=["a", "b"])
def test_a_link_click_is_offered_to_the_hub_whose_frame_painted_it(
    hub: HubId,
) -> None:
    offered, _ = _click_in(hub)
    assert offered == [hub.wire_token]


def test_a_link_click_carries_the_href_to_the_agent() -> None:
    _, queued = _click_in(_HUB_B)
    assert [(ev.event_kind, ev.value) for ev in queued] == [("link_clicked", _HREF)]
