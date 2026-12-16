"""InteractionDelivery.stamped: an interaction gets its scene, or it is a defect."""

from __future__ import annotations

import pytest

from punt_lux.display.interaction_delivery import InteractionDelivery
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.wire.model.identity import HubId, HubScopedKey
from punt_lux.wire.model.messages.remote_invocation import RemoteEventHandlerInvocation

_HUB = HubId("hub-a.invalid", 1)
_SCENE = HubScopedKey(_HUB, "s1")


def _event(
    kind: str, scene_id: str | None = None, hub_token: str | None = None
) -> RemoteEventHandlerInvocation:
    return RemoteEventHandlerInvocation(
        element_id="t",
        action=kind,
        event_kind=kind,
        scene_id=scene_id,
        hub_token=hub_token,
    )


def test_an_event_without_a_scene_takes_the_current_one() -> None:
    stamped = InteractionDelivery.stamped(_event("button_clicked"), _SCENE)
    assert stamped.scene_id == "s1"


def test_an_event_takes_the_painting_hubs_token() -> None:
    stamped = InteractionDelivery.stamped(_event("button_clicked"), _SCENE)
    assert stamped.hub_token == _HUB.wire_token


def test_a_menu_event_keeps_its_hub_routing_and_gets_no_scene() -> None:
    stamped = InteractionDelivery.stamped(
        _event("menu_clicked", hub_token="h1"), _SCENE
    )
    assert stamped.scene_id is None


def test_a_node_toggle_with_no_scene_anywhere_is_a_programmer_error() -> None:
    with pytest.raises(ProgrammerError, match="no scene"):
        InteractionDelivery.stamped(_event("node_toggled"), None)


def test_a_node_toggle_with_a_scene_is_queued() -> None:
    stamped = InteractionDelivery.stamped(_event("node_toggled", scene_id="s9"), None)
    assert stamped.scene_id == "s9"
