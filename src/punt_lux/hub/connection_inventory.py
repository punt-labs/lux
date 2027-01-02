"""Read the Hub's live clients for its authenticated Display only."""

from __future__ import annotations

import time
from collections import defaultdict
from pathlib import PurePath
from typing import TYPE_CHECKING, Self, final

from punt_lux.wire.model.inventory_client import InventoryClient

if TYPE_CHECKING:
    from punt_lux.hub.hub_clients import HubClientRegistry
    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.client_identity import ClientIdentity


@final
class ConnectionInventory:
    """Compare snapshots on the replicator thread, including during idle ticks."""

    _clients: HubClientRegistry
    _store: HubDisplay
    _last: tuple[InventoryClient, ...] | None
    _next_check: float
    __slots__ = ("_clients", "_last", "_next_check", "_store")

    def __new__(cls, clients: HubClientRegistry, store: HubDisplay) -> Self:
        self = super().__new__(cls)
        self._clients = clients
        self._store = store
        self._last = None
        self._next_check = 0.0
        return self

    def changed(self) -> bool:
        """Check at most once a second even while scenes stream continuously."""
        now = time.monotonic()
        if now < self._next_check:
            return False
        self._next_check = now + 1.0
        return self._last != self._snapshot()

    def read(self) -> tuple[InventoryClient, ...]:
        """Read fresh on every menu send, including reconnects and retries."""
        self._last = self._snapshot()
        return self._last

    def _snapshot(self) -> tuple[InventoryClient, ...]:
        with self._store.write_lock():
            live = self._clients.live_sessions()
            rooms = self._store.rooms.client_rooms(live)
            scenes: dict[ConnectionId, set[str]] = defaultdict(set)
            for scene in self._store.live_scene_ids():
                for owner in self._store.scene_owners(scene):
                    scenes[owner.connection_id].add(scene)
            return tuple(
                self._row(key, session.identity, rooms.get(key, ""), scenes[key])
                for key, session in live.items()
            )

    @staticmethod
    def _row(
        key: ConnectionId, identity: ClientIdentity | None, room: str, scenes: set[str]
    ) -> InventoryClient:
        name = identity.program if identity else ""
        if "/" in name or "\\" in name:
            name = ""
        repo = identity.repo if identity else None
        project = PurePath(repo.replace("\\", "/")).name if repo else ""
        return InventoryClient(key, name, project, room, tuple(sorted(scenes)))
