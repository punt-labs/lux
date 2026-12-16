"""Per-scene widget state and popup slots, keyed by (Hub, scene id)."""

from __future__ import annotations

from collections import deque
from typing import Self

from punt_lux.display.replica.popup_ledger import PopupLedger
from punt_lux.display.replica.table_states import TableStates
from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.display.replica.wire_scalar_shape import WireScalar
from punt_lux.wire.model.identity import HubScopedKey, HubScopedStore


class WidgetStateStore:
    """Keep one display-side widget state per live Hub-scoped scene.

    The store also retires the popup slots of whatever it forgets, so every path
    that takes a scene or an element out of the replica ends its popup state too.
    """

    _by_scene: HubScopedStore[WidgetState]
    _popups: PopupLedger
    # Outlives every scene: ImGui keeps a table when its scene is replaced.
    _tables: TableStates

    def __new__(cls, popups: PopupLedger) -> Self:
        self = super().__new__(cls)
        self._by_scene = HubScopedStore()
        self._popups = popups
        self._tables = TableStates()
        return self

    def __len__(self) -> int:
        return len(self._by_scene)

    def hub_count(self) -> int:
        return self._by_scene.hub_count()

    def open(self, key: HubScopedKey) -> WidgetState:
        """Start and return fresh widget state for a scene new to its frame."""
        state = WidgetState(self._tables)
        self._by_scene.put(key, state)
        return state

    def blank(self) -> WidgetState:
        """Return a state sharing the table records, kept by no scene."""
        return WidgetState(self._tables)

    def get(self, key: HubScopedKey) -> WidgetState | None:
        return self._by_scene.get(key)

    def snapshots(self) -> dict[str, dict[str, WireScalar]]:
        """Every tracked scene's curated snapshot, flattened across Hubs."""
        return {
            key.local: state.observable_snapshot()
            for key, state in self._by_scene.entries()
        }

    def of_scene(self, scene_id: str) -> WidgetState | None:
        """Return the state of the scene named ``scene_id`` under any Hub."""
        return self._by_scene.flatten().get(scene_id)

    def in_hub(self, scene_id: str, hub_token: str) -> WidgetState | None:
        """Return the state of ``scene_id`` in the Hub that declared ``hub_token``.

        A token names one Hub; two Hubs can hold the same scene id, so a scene in
        the other Hub never answers for it.
        """
        by_hub = {
            (key.local, key.hub.wire_token): state
            for key, state in self._by_scene.entries()
        }
        return by_hub.get((scene_id, hub_token))

    def discard(self, key: HubScopedKey) -> None:
        """Forget a scene's widget state and its popups."""
        self._by_scene.remove(key)
        self._popups.retire_scene(key)

    def clear(self) -> None:
        """Forget every scene's widget state and popups."""
        self._by_scene = HubScopedStore()
        self._popups.clear()

    def retire_elements(self, key: HubScopedKey, stale_ids: set[str]) -> None:
        """Drop departed elements' state and popup slots; reset session slots."""
        self._popups.retire(key, stale_ids)
        widget_state = self._by_scene.get(key)
        if widget_state is None:
            return
        deque(map(widget_state.discard_for, stale_ids), maxlen=0)
        widget_state.reset_session_slots()
