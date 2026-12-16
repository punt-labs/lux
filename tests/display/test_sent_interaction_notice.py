"""A sent interaction tells its kind it left, and only when it names a scene."""

from __future__ import annotations

from unittest.mock import MagicMock

from punt_lux.display.replica import WidgetState
from punt_lux.display.replica.node_open_pending import NodeOpenPending
from punt_lux.display.replica.table_states import TableStates
from punt_lux.display.sent_interaction_notice import SentInteractionNotice
from punt_lux.wire.model import RemoteEventHandlerInvocation


def _toggle(scene_id: str | None) -> RemoteEventHandlerInvocation:
    return RemoteEventHandlerInvocation(
        element_id="tree",
        action="changed",
        event_kind="node_toggled",
        scene_id=scene_id,
        hub_token="hub-a",
        value={"node_id": "a", "open": True},
    )


def test_a_sent_toggle_gives_its_hold_up_to_the_next_push() -> None:
    ws = WidgetState(TableStates())
    scenes = MagicMock()
    scenes.widget_state_for.return_value = ws
    pending = NodeOpenPending(ws, "tree")
    pending.hold("a", is_open=True)

    SentInteractionNotice(scenes).left(_toggle("s1"))
    ws.reset_session_slots()

    assert pending.confirm("a", authoritative=False) is False


def test_an_event_naming_no_scene_asks_for_no_widget_state() -> None:
    scenes = MagicMock()

    SentInteractionNotice(scenes).left(_toggle(None))

    scenes.widget_state_for.assert_not_called()


def test_a_scene_without_widget_state_is_left_alone() -> None:
    scenes = MagicMock()
    scenes.widget_state_for.return_value = None

    SentInteractionNotice(scenes).left(_toggle("s1"))

    scenes.widget_state_for.assert_called_once_with("s1", hub_token="hub-a")
