"""Resolve Room membership from a live window and its Display decision."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace
from typing import TYPE_CHECKING, NamedTuple, Self, final

from punt_lux.hub.layout_authority import LayoutAuthority
from punt_lux.hub.outside_clients import OutsideClients
from punt_lux.hub.room_visits import RoomVisits
from punt_lux.hub.room_writer import RoomWriter
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.elements.terminal import TerminalElement
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.operations.room_status import RoomStatus

if TYPE_CHECKING:
    from collections.abc import Generator

    from punt_lux.hub.hub_clients import HubClientRegistry
    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.room_placement import RoomPlacement
    from punt_lux.wire.model.scope import Scope


class RoomSeat(NamedTuple):
    """Supply the current Room, verified writer and confirmed layout together."""

    room_id: str
    author: str
    layout_id: str


@final
class RoomPlacements:
    """Keep local decisions under the store lock, including while headless."""

    _store: HubDisplay
    _clients: HubClientRegistry
    _places: LayoutAuthority
    _origins: dict[tuple[ConnectionId, str], float]
    _revision: int
    _outside: OutsideClients
    _visits: RoomVisits
    __slots__ = (
        "_clients",
        "_origins",
        "_outside",
        "_places",
        "_revision",
        "_store",
        "_visits",
    )

    def __new__(cls, store: HubDisplay, clients: HubClientRegistry) -> Self:
        self = super().__new__(cls)
        self._store = store
        self._clients = clients
        self._places = LayoutAuthority("")
        self._origins = {}
        self._revision = 0
        self._outside = OutsideClients(store.frames, clients)
        self._visits = RoomVisits()
        return self

    @contextmanager
    def hold(self, scope: Scope) -> Generator[RoomSeat | None]:
        """Hold a local seat across a read or commit, rejecting interrupted visits."""
        with self._store.write_lock():
            room = self.room_for(scope)
            revision = self.revision_for(scope)
        # The operating system lookup may block. Do it outside the store lock.
        author = RoomWriter.identify(scope) if room else None
        with self._store.write_lock():
            layout = self.layout_for(scope)
            if (
                room
                and layout
                and author
                and revision == self.revision_for(scope)
                and room == self.room_for(scope)
            ):
                yield RoomSeat(room, author, layout)
            else:
                yield None

    def connected(self, dial: str) -> None:
        """Fence the previous Display before a new one can receive the manifest."""
        with self._store.write_lock():
            self._places = LayoutAuthority(dial)
            self._invalidate()

    def _invalidate(self) -> None:
        self._outside = OutsideClients(self._store.frames, self._clients)
        self._visits.clear()
        self._revision += 1

    def malformed(self, received_on: str) -> None:
        """Revoke authority when the current Display sends invalid placement data."""
        with self._store.write_lock():
            if self._places.refuse(received_on):
                self._invalidate()

    def layout_for(self, scope: Scope) -> str | None:
        """Return the confirmed layout of a currently seated caller."""
        with self._store.write_lock():
            return self._places.layout_id if self.room_for(scope) else None

    def revision_for(self, scope: Scope) -> int:
        """Return a revision specific to the caller and the window placing it."""
        with self._store.write_lock():
            window = (
                self._terminal_window(scope.origin.session)
                if scope.origin
                else self._outside.window(scope.connection_id)
            )
            return self._visits.revision(scope, window)

    def disconnected(self, connection: ConnectionId) -> None:
        """Cancel pending visits even if the same connection returns immediately."""
        with self._store.write_lock():
            self._visits.disconnect(connection)
            self._revision += 1

    def inherit(self, frame_id: str, room: str) -> None:
        """Finish a new installation without overriding a prior assignment."""
        with self._store.write_lock():
            frames = self._store.frames
            if not frames.has_content(frame_id):
                return
            if not self._places.inherit(frame_id, frames.generation_of(frame_id), room):
                return
            scenes = frames.scenes_in_frame(frame_id)
            if any(
                frames.presentation_for(sid).initial_room is not None for sid in scenes
            ):
                return
            for sid in scenes:
                frames.record(
                    sid, replace(frames.presentation_for(sid), initial_room=room)
                )

    @property
    def revision(self) -> int:
        """Return the change counter for detecting departures and returns."""
        with self._store.write_lock():
            return self._revision

    def receive(
        self,
        frame_id: str,
        scene_id: str,
        decision: RoomPlacement,
        *,
        received_on: str = "",
    ) -> bool:
        """Apply a placement from the Display only to its live showing."""
        with self._store.write_lock():
            frames = self._store.frames
            if (
                frames.generation_of(frame_id) != decision.generation
                or SceneId(scene_id) not in frames.scenes_in_frame(frame_id)
                or not frames.has_content(frame_id)
            ):
                return False
            match self._places.admit(frame_id, decision, received_on):
                case "stale":
                    return False
                case "collision":
                    self._invalidate()
                    return False
                case "changed":
                    self._moved(frame_id)
            self._revision += 1
            if not decision.layout_id:
                return False
            self._outside.place(frame_id, SceneId(scene_id), decision)
            return True

    def _moved(self, frame: str) -> None:
        """Retire other visits only when their own terminal has a second claim."""
        self._visits.moved(frame)
        for root in self._store.scene_roots(SceneId(frame)):
            if isinstance(root, TerminalElement):
                claims = self._terminal_claims(root.session)
                if frame in claims:
                    for other in claims:
                        self._visits.moved(other)

    def removed(self, scene_id: SceneId) -> None:
        """Retire an empty window on clear, expiry or close under the store lock."""
        frames = self._store.frames
        frame = frames.presentation_for(scene_id).frame_id
        if not frames.has_content(frame) and self._places.forget(frame):
            self._visits.moved(frame)
            self._revision += 1

    def initial(self, scope: Scope, frame_id: str) -> str | None:
        """Copy the caller's assignment once, preserving later user decisions."""
        if self._store.frames.has_content(frame_id):
            return self.frame_room(frame_id)
        room = self.room_for(scope)
        if scope.origin and not room:
            return ""
        return room

    def frame_room(self, frame_id: str) -> str | None:
        """Return the assigned Room independently of panel visibility."""
        with self._store.write_lock():
            decision = self._places.get(frame_id)
            frames = self._store.frames
            if not frame_id or not frames.has_content(frame_id):
                return None
            if decision and decision.generation == frames.generation_of(frame_id):
                if decision.minimized and self._is_context(frame_id):
                    return None
                return decision.room or None
            return self._places.initial(frame_id, frames.generation_of(frame_id))

    def _is_context(self, frame_id: str) -> bool:
        owner = ConnectionScopedId.from_composed(frame_id).connection_id
        identity = self._clients.identity_of(owner)
        if identity and identity.kind in ("app", "applet"):
            return True
        return self._outside.window(owner) == frame_id

    def _terminal_room(self, session: str) -> str | None:
        return self.frame_room(self._terminal_window(session))

    def _terminal_window(self, session: str) -> str:
        if not session:
            return ""
        matches = self._terminal_claims(session)
        if len(matches) != 1:
            return ""
        frame = matches[0]
        decision = self._places.get(frame)
        return frame if decision and not decision.minimized else ""

    def _terminal_claims(self, session: str) -> list[str]:
        matches: list[str] = []
        for owner, client in self._clients.live_sessions().items():
            if client.identity is None or not client.identity.is_terminal_daemon:
                continue
            frame = ConnectionScopedId.compose(owner, f"terminal-{session}")
            if self._shows_terminal(frame, session):
                matches.append(frame)
        return matches

    def _shows_terminal(self, frame: str, session: str) -> bool:
        return any(
            isinstance(root, TerminalElement) and root.session == session
            for root in self._store.scene_roots(SceneId(frame))
        )

    def room_for(self, scope: Scope) -> str | None:
        """Resolve a caller's origin here, never from the currently viewed Room."""
        with self._store.write_lock():
            if (
                not scope.is_contact
                or scope.connection_id not in self._clients.live_sessions()
            ):
                return None
            if scope.origin:
                return self._terminal_room(scope.origin.session)
            return self.frame_room(self._outside.window(scope.connection_id))

    def window_room(self, scope: Scope, frame_id: str) -> str | None:
        """Resolve a service interaction for exactly its Hub-selected window."""
        with self._store.write_lock():
            if not scope.is_contact or not self._places.get(frame_id):
                return None
            owner = ConnectionScopedId.from_composed(frame_id).connection_id
            if (
                owner != scope.connection_id
                or owner not in self._clients.live_sessions()
            ):
                return None
            if not self._is_context(frame_id):
                return None
            return self.frame_room(frame_id)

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
        names = self._outside.names(room, self.frame_room)
        for key, connected in tuple(self._origins.items()):
            owner, session = key
            client = live.get(owner)
            if not client or client.connected_at != connected:
                del self._origins[key]
            elif client.identity and self._terminal_room(session) == room:
                names.append(client.identity.name)
        return tuple(sorted(names))
