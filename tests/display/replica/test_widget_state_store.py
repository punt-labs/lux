"""WidgetStateStore — table records outlive the scene whose state held them."""

from __future__ import annotations

from punt_lux.display.replica.popup_ledger import PopupLedger
from punt_lux.display.replica.widget_state_store import WidgetStateStore
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.identity import HubScopedKey

_KEY = HubScopedKey(HubId("pembroke", 100), "scene")


def test_a_scene_opened_after_a_discard_sees_the_same_table_records() -> None:
    store = WidgetStateStore(PopupLedger())
    first = store.open(_KEY).table_states.state_for(7, 1)
    store.discard(_KEY)
    assert store.open(_KEY).table_states.state_for(7, 1) is first


def test_scenes_open_at_once_share_table_records() -> None:
    store = WidgetStateStore(PopupLedger())
    other = HubScopedKey(HubId("pembroke", 100), "other")
    assert store.open(_KEY).table_states is store.open(other).table_states
