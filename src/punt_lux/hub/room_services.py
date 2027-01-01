"""Build Room operations and terminal click handling for one Hub store."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.click_queue import ClickQueue
from punt_lux.hub.path_clicks import PlacedPathOpener, hub_path_opener
from punt_lux.hub.terminal_notices import TerminalNotices
from punt_lux.operations.board import PlacedWriters
from punt_lux.operations.peer_reads.peers import FrameRoster
from punt_lux.operations.peer_reads.sharing import FrameSharing
from punt_lux.operations.room_requests import RoomAccess
from punt_lux.operations.terminal_paths import TerminalPathOpening

if TYPE_CHECKING:
    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.hub.replicator import HubReplicator
    from punt_lux.operations.terminal_paths import PathServices


@final
class RoomServices:
    """Keep one placement authority across MCP, REST, Files and peer links."""

    __slots__ = ("_access", "_frames", "_store")
    _store: HubDisplay
    _access: RoomAccess
    _frames: FrameSharing

    def __new__(cls, store: HubDisplay) -> Self:
        self = super().__new__(cls)
        self._store = store
        self._access = RoomAccess(store, store.rooms)
        self._frames = FrameSharing(store, store.rooms.hold, FrameRoster())
        return self

    @property
    def access(self) -> RoomAccess:
        """Share permits issued by MCP with the REST request redeeming them."""
        return self._access

    @property
    def frames(self) -> FrameSharing:
        """Use the same authenticated links for every frame reader."""
        return self._frames

    def writers(self) -> PlacedWriters:
        """Resolve the local author's Room at commit time."""
        return PlacedWriters(self._store.rooms)

    def bind_paths(self, services: PathServices, replicator: HubReplicator) -> None:
        """Capture the clicked terminal's placement before queueing file lookup."""
        opening = TerminalPathOpening(
            services, TerminalNotices(self._store, replicator)
        )
        queue = ClickQueue(opening.open, opening.busy)
        hub_path_opener.bind(PlacedPathOpener(self._store.rooms, queue))
