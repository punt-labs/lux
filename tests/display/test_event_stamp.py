"""InteractionDelivery.stamped: an interaction gets its scene, or is refused."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from punt_lux.display.interaction_delivery import InteractionDelivery
from punt_lux.wire.model.messages.remote_invocation import RemoteEventHandlerInvocation

if TYPE_CHECKING:
    import pytest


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
    stamped = InteractionDelivery.stamped(_event("button_clicked"), "s1")
    assert stamped is not None
    assert stamped.scene_id == "s1"


def test_a_menu_event_keeps_its_hub_routing_and_gets_no_scene() -> None:
    stamped = InteractionDelivery.stamped(_event("menu_clicked", hub_token="h1"), "s1")
    assert stamped is not None
    assert stamped.scene_id is None


def test_a_node_toggle_with_no_scene_anywhere_is_refused_and_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.ERROR):
        refused = InteractionDelivery.stamped(_event("node_toggled"), None)
    assert refused is None
    assert "no scene" in caplog.text


def test_a_node_toggle_with_a_scene_is_queued() -> None:
    stamped = InteractionDelivery.stamped(_event("node_toggled", scene_id="s9"), None)
    assert stamped is not None
