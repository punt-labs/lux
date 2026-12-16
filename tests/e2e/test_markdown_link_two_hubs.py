"""A markdown link click reaches the Hub whose frame painted the block.

Two Hubs can show the same scene id. The click the user makes in one Hub's frame
crosses the real Display delivery to that Hub's connection, not whichever Hub the
flattened scene-owner map holds.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from punt_lux.display.interaction_delivery import InteractionDelivery
from punt_lux.display.markdown_links import MarkdownLinks
from punt_lux.wire.model import RemoteEventHandlerInvocation
from punt_lux.wire.model.elements.markdown import MarkdownElement
from punt_lux.wire.model.handlers.remote_dispatch import RemoteDispatchGroup
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.identity import HubId
from punt_lux.wire.model.link_interaction import LinkClicked

pytestmark = pytest.mark.integration

_HUB_A = HubId("host-a", 1)
_HUB_B = HubId("host-b", 2)
_FD_A = 11
_FD_B = 22
_HREF = "docs/README.md"


def _click_in(hub: HubId) -> tuple[list[object], list[RemoteEventHandlerInvocation]]:
    """Click ``_HREF`` in a block painted by ``hub``; return sockets and invocations."""
    scenes = MagicMock()
    scenes.scene_to_owner = {"main": _FD_A}  # the flattened map keeps one Hub
    listener = MagicMock()
    listener.fd_to_client = {_FD_A: "sock-a", _FD_B: "sock-b"}
    listener.fd_for_hub_token.side_effect = {
        _HUB_A.wire_token: _FD_A,
        _HUB_B.wire_token: _FD_B,
    }.get
    sent_to: list[object] = []

    def send(sock: object, _msg: object) -> bool:
        sent_to.append(sock)
        return True

    listener.sender.send_to_client.side_effect = send
    delivery = InteractionDelivery(
        socket_listener=listener, sender=listener.sender, scenes=scenes
    )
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
    delivery.deliver(tuple(InteractionDelivery.stamped(ev, scene) for ev in queued))
    return sent_to, queued


@pytest.mark.parametrize(
    ("hub", "sock"), [(_HUB_A, "sock-a"), (_HUB_B, "sock-b")], ids=["a", "b"]
)
def test_a_link_click_is_sent_to_the_hub_whose_frame_painted_it(
    hub: HubId, sock: str
) -> None:
    sent_to, _ = _click_in(hub)
    assert sent_to == [sock]


def test_a_link_click_carries_the_href_to_the_agent() -> None:
    _, queued = _click_in(_HUB_B)
    assert [(ev.event_kind, ev.value) for ev in queued] == [("link_clicked", _HREF)]
