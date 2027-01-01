"""Resolve Room membership from a live window and its Display decision."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.elements.terminal import TerminalElement
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.operations.room_status import RoomStatus

if TYPE_CHECKING:
    from punt_lux.hub.hub_clients import HubClientRegistry
    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.room_placement import RoomPlacement
    from punt_lux.wire.model.scope import Scope


@final
class RoomPlacements:
    """Keep local decisions under the store lock, including while headless."""

    _store: HubDisplay
    _clients: HubClientRegistry
    _places: dict[str, RoomPlacement]
    _origins: dict[tuple[ConnectionId, str], float]
    _revision: int
    __slots__ = ("_clients", "_origins", "_places", "_revision", "_store")

    def __new__(cls, store: HubDisplay, clients: HubClientRegistry) -> Self:
        self = super().__new__(cls)
        self._store = store
        self._clients = clients
        self._places = {}
        self._origins = {}
        self._revision = 0
        return self

    @property
    def revision(self) -> int:
        """Return the change counter for detecting departures and returns."""
        with self._store.write_lock():
            return self._revision

    def receive(self, frame_id: str, scene_id: str, decision: RoomPlacement) -> bool:
        """Apply a placement from the Display only to its live showing."""
        with self._store.write_lock():
            frames = self._store.frames
            if (
                frames.generation_of(frame_id) != decision.generation
                or SceneId(scene_id) not in frames.scenes_in_frame(frame_id)
                or not frames.has_content(frame_id)
            ):
                return False
            if not decision.supersedes(self._places.get(frame_id)):
                return False
            self._places[frame_id] = decision
            self._revision += 1
            return True

    def frame_room(self, frame_id: str) -> str | None:
        """Return the assigned Room independently of panel visibility."""
        with self._store.write_lock():
            decision = self._places.get(frame_id)
            frames = self._store.frames
            if (
                decision
                and decision.generation == frames.generation_of(frame_id)
                and frames.has_content(frame_id)
            ):
                return decision.room or None
            return None

    def _terminal_room(self, session: str) -> str | None:
        if not session:
            return None
        for owner, client in self._clients.live_sessions().items():
            if client.identity is None or not client.identity.is_terminal_daemon:
                continue
            frame = ConnectionScopedId.compose(owner, f"terminal-{session}")
            if self._shows_terminal(frame, session):
                return self.frame_room(frame)
        return None

    def _shows_terminal(self, frame: str, session: str) -> bool:
        decision = self._places.get(frame)
        if not decision or decision.minimized:
            return False
        return any(
            isinstance(root, TerminalElement) and root.session == session
            for root in self._store.scene_roots(SceneId(frame))
        )

    def room_for(self, scope: Scope) -> str | None:
        """Resolve a caller's origin here, never from the currently viewed Room."""
        with self._store.write_lock():
            return (
                self._terminal_room(scope.origin.session) if scope.is_contact else None
            )

    def observe(self, scope: Scope) -> None:
        """Remember each live participant separately from the scenes it owns."""
        with self._store.write_lock():
            client = self._clients.session_of(scope.connection_id)
            if scope.is_contact and scope.origin and client:
                self._origins[scope.connection_id, scope.origin.session] = (
                    client.connected_at
                )

    def status(self, scope: Scope) -> RoomStatus:
        """List only local sessions present in the same Room as the caller."""
        with self._store.write_lock():
            self.observe(scope)
            room = self.room_for(scope)
            return RoomStatus(room_id=room, local=self._roster(room) if room else ())

    def _roster(self, room: str) -> tuple[str, ...]:
        live = self._clients.live_sessions()
        names: list[str] = []
        for key, connected in tuple(self._origins.items()):
            owner, session = key
            client = live.get(owner)
            if not client or client.connected_at != connected:
                del self._origins[key]
            elif client.identity and self._terminal_room(session) == room:
                names.append(client.identity.name)
        return tuple(sorted(names))
