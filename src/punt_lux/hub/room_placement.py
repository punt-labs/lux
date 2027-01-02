"""Resolve Room membership from a live window and its Display decision."""

from __future__ import annotations

import time
from contextlib import contextmanager
from dataclasses import replace
from typing import TYPE_CHECKING, NamedTuple, Self, final

from punt_lux.hub.click_launches import ClickLaunches
from punt_lux.hub.frame_owners import ContactWindows, FrameKey, TerminalClaims
from punt_lux.hub.layout_authority import LayoutAuthority
from punt_lux.hub.outside_clients import OutsideClients
from punt_lux.hub.room_participants import RoomParticipants
from punt_lux.hub.room_snapshot import FrameSource, PlacedFrame, RoomFrameSnapshot
from punt_lux.hub.room_visits import RoomContact, RoomVisits
from punt_lux.hub.room_writer import RoomWriter
from punt_lux.hub.terminal_clicks import TerminalClicks
from punt_lux.wire.operations.room_status import RoomStatus

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Mapping

    from punt_lux.hub.callback_ports import CallbackListener
    from punt_lux.hub.client_lifecycle import ClientLifecycle
    from punt_lux.hub.client_session import ClientSession
    from punt_lux.hub.hub_clients import HubClientRegistry
    from punt_lux.hub.hub_display import HubDisplay, StoreContext
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.ids import ElementId, SceneId
    from punt_lux.wire.model.room_placement import RoomPlacement
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.operations.room_status import RemoteParticipant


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
    _lifecycle: ClientLifecycle
    _places: LayoutAuthority
    _participants: RoomParticipants
    _changed: Callable[[str], None]
    _remote: Callable[[str, str], tuple[RemoteParticipant, ...]]
    _revision: int
    _outside: OutsideClients
    _visits: RoomVisits
    _clicks: TerminalClicks
    _launches: ClickLaunches
    _terminals: TerminalClaims
    __slots__ = (
        "_changed",
        "_clicks",
        "_clients",
        "_launches",
        "_lifecycle",
        "_outside",
        "_participants",
        "_places",
        "_remote",
        "_revision",
        "_store",
        "_terminals",
        "_visits",
    )

    def __new__(
        cls,
        store: HubDisplay,
        context: StoreContext,
        clock: Callable[[], float] = time.monotonic,
    ) -> Self:
        self = super().__new__(cls)
        self._store = store
        clients = context.clients
        self._clients = clients
        self._lifecycle = context.lifecycle
        self._places = LayoutAuthority("")
        self._participants = RoomParticipants(clients)
        self._changed = lambda _layout: None
        self._remote = lambda _layout, _room: ()
        self._revision = 0
        self._outside = OutsideClients(store.frames, clients)
        self._visits = RoomVisits()
        self._clicks = TerminalClicks(store, self._visits)
        self._terminals = TerminalClaims(store, clients)
        self._launches = ClickLaunches(store, clients, clock)
        return self

    @property
    def launches(self) -> ClickLaunches:
        """Return the pending launches invalidated with the current layout."""
        return self._launches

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
            self._notify()
            self._places = LayoutAuthority(dial)
            self._invalidate()

    def _invalidate(self) -> None:
        self._launches.invalidate()
        self._outside = OutsideClients(self._store.frames, self._clients)
        self._visits.clear()
        self._revision += 1

    def accepts(self, received_on: str) -> bool:
        """Check the Display connection while accepting a user action."""
        return self._places.accepts(received_on)

    def malformed(self, received_on: str) -> None:
        """Revoke authority when the current Display sends invalid placement data."""
        with self._store.write_lock():
            old = self._places.layout_id
            if self._places.refuse(received_on):
                self._invalidate()
                self._changed(old)

    def layout_for(self, scope: Scope) -> str | None:
        """Return the confirmed layout of a currently seated caller."""
        with self._store.write_lock():
            return self._places.layout_id if self.room_for(scope) else None

    def terminal_click(
        self, scene: SceneId, element: ElementId, session: str
    ) -> Scope | None:
        """Capture the user's actual terminal before the file lookup is queued."""
        return self._clicks.bind(scene, element, session)

    def revision_for(self, scope: Scope) -> int:
        """Return a revision specific to the caller and the window placing it."""
        with self._store.write_lock():
            if scope.clicked:
                return self._visits.click_revision(scope, scope.clicked.frame)
            return self._visits.revision(scope, self._window(scope))

    def frame_source(self) -> FrameSource:
        """Resolve the current Display authority again on each peer read."""
        return FrameSource(self._store, lambda: self._places, self._window)

    def _window(self, scope: Scope) -> str:
        if scope.origin:
            matches = self._terminals.matching(scope.origin.session)
            return TerminalClaims.visible(matches, self._places)
        return self._outside.window(scope.connection_id, scope.reader_identity)

    def snapshot(self, scope: Scope) -> RoomFrameSnapshot | None:
        """Capture one uninterrupted visit and each visible output's placement."""
        with self._store.write_lock():
            room = self.room_for(scope)
            layout = self._places.layout_id
            if not room or not layout:
                return None
            frames = self._store.frames
            window = self._window(scope)
            if not frames.readable_scenes({window: frames.generation_of(window)}).get(
                window
            ):
                return None
            placed = self._members(room)
            return RoomFrameSnapshot(
                self._visits.revision(scope, window), placed, room, layout
            )

    def _members(self, room: str) -> tuple[PlacedFrame, ...]:
        """Index live presentations once. Rootless records await a blank repaint."""
        frames = self._store.frames
        keys = dict.fromkeys(
            frames.recorded(sid).frame_id for sid in self._store.all_scene_ids()
        )
        locations = (self._location(key) for key in keys)
        return tuple(frame for assigned, frame in locations if assigned == room)

    def _location(self, frame_id: str) -> tuple[str | None, PlacedFrame]:
        """Include newly inherited output before the Display replies."""
        generation = self._store.frames.generation_of(frame_id)
        decision = self._places.get(frame_id)
        if decision is None or decision.generation != generation:
            return self._places.initial(frame_id, generation), PlacedFrame(
                frame_id, generation, minimized=False
            )
        frame = PlacedFrame(frame_id, generation, decision.minimized, decision.serial)
        if decision.minimized and self._is_context(frame_id):
            return None, frame
        return decision.room or None, frame

    def disconnected(self, connection: ConnectionId) -> None:
        """Cancel pending visits even if the same connection returns immediately."""
        with self._store.write_lock():
            self._visits.disconnect(connection)
            self._participants.forget(connection)
            self._revision += 1
            self._notify()

    def control_listener(self, scope: Scope) -> CallbackListener | None:
        """Select only the live app listener, excluding reserved service roles."""
        with self._store.write_lock():
            session = self._clients.live_sessions().get(scope.connection_id)
            if not session or not session.identity or not scope.is_contact:
                return None
            identity = session.identity
            if identity.kind not in ("app", "applet") or identity.is_terminal_daemon:
                return None
            if scope.files_session or self._store.files.serves(scope.connection_id):
                return None
            return session.listener

    def control_visit(
        self, scope: Scope, frame: str, listener: CallbackListener
    ) -> tuple[str, int] | None:
        """Each launched window has an independent visit on the same listener."""
        with self._store.write_lock():
            if self.control_listener(scope) is not listener:
                return None
            room = self.window_room(scope, frame)
            return (room, self._visits.click_revision(scope, frame)) if room else None

    def files_visit(self, scope: Scope, scene: SceneId) -> tuple[str, int] | None:
        """Bind a queued click to the provider's own uninterrupted showing."""
        with self._store.write_lock():
            if not self._store.files.bound(scene):
                return None
            room = self.frame_room(scene)
            return (room, self._visits.revision(scope, scene)) if room else None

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
            key = FrameKey(frame_id)
            scene = key.live_scene(self._store.frames, scene_id, decision.generation)
            if scene is None:
                return False
            old = self._places.layout_id
            match self._places.admit(frame_id, decision, received_on):
                case "stale":
                    return False
                case "collision":
                    self._invalidate()
                    self._changed(old)
                    return False
                case "changed":
                    self._terminals.moved(frame_id, self._visits)
            self._revision += 1
            if not decision.layout_id:
                self._notify()
                return False
            self._participants.bind_layout(decision.layout_id)
            if not key.publication:
                self._place_client(key, scene, decision)
            self._notify()
            return True

    def _place_client(
        self, key: FrameKey, scene_id: SceneId, decision: RoomPlacement
    ) -> None:
        self._outside.place(key.value, scene_id, decision)
        if decision.user_placed:
            owner = key.owner
            if self._outside.window(owner) == key.value:
                self._participants.outside(owner)

    def removed(self, scene_id: SceneId) -> None:
        """Retire an empty window on clear, expiry or close under the store lock."""
        frames = self._store.frames
        frame = frames.presentation_for(scene_id).frame_id
        if not frames.has_content(frame):
            self._visits.moved(frame)
            if self._places.forget(frame):
                self._revision += 1
                self._notify()

    def initial(self, scope: Scope, frame_id: str) -> str | None:
        """Copy the caller's assignment once, preserving later user decisions."""
        if self._store.frames.has_content(frame_id):
            return self.frame_room(frame_id) or self._places.hint(
                frame_id, self._store.frames.generation_of(frame_id)
            )
        if scope.files_session:
            # The origin is attribution. The user's ticket or click supplies
            # the assignment before the Files write releases this lock.
            return None
        room = self.room_for(scope)
        if scope.origin and not room:
            return ""
        return room

    def frame_room(self, frame_id: str) -> str | None:
        """Return the assigned Room independently of panel visibility."""
        with self._store.write_lock():
            if not frame_id or not self._store.frames.has_content(frame_id):
                return None
            room, _ = self._location(frame_id)
            return room

    def _is_context(self, frame_id: str) -> bool:
        key = FrameKey(frame_id)
        if key.publication:
            return False
        owner = key.owner
        frames = self._store.frames
        return self._outside.anchors(owner, frame_id) or any(
            frames.presentation_for(sid).launch_seat
            for sid in frames.scenes_in_frame(frame_id)
        )

    def _eligible(
        self, scope: Scope, live: Mapping[ConnectionId, ClientSession]
    ) -> bool:
        if not scope.is_contact or scope.provider_room or scope.files_session:
            return False
        if self._store.files.serves(scope.connection_id):
            return False
        return RoomContact(scope).matches(live.get(scope.connection_id))

    def room_for(self, scope: Scope) -> str | None:
        """Resolve a caller's origin here, never from the currently viewed Room."""
        with self._store.write_lock():
            if scope.clicked:
                if scope.connection_id not in self._clients.live_sessions():
                    return None
                return (
                    scope.clicked.room
                    if self._clicks.current(scope, scope.clicked)
                    else None
                )
            if not self._eligible(scope, self._clients.live_sessions()):
                return None
            return self.frame_room(self._window(scope))

    def window_room(self, scope: Scope, frame_id: str) -> str | None:
        """Resolve a service interaction for exactly its Hub-selected window."""
        with self._store.write_lock():
            if not scope.is_contact or not self._places.get(frame_id):
                return None
            if not self._is_context(frame_id):
                return None
            owner = FrameKey(frame_id).owner
            if (
                owner != scope.connection_id
                or owner not in self._clients.live_sessions()
            ):
                return None
            return self.frame_room(frame_id)

    def observe(self, scope: Scope) -> None:
        """Remember each live participant separately from the scenes it owns."""
        with self._store.write_lock():
            if self._participants.observe(scope):
                self._notify()

    def _notify(self) -> None:
        if layout := self._places.layout_id:
            self._changed(layout)

    def bind_presence(
        self,
        changed: Callable[[str], None],
        remote: Callable[[str, str], tuple[RemoteParticipant, ...]],
    ) -> None:
        """Install mesh callbacks for one Hub runtime under the placement lock."""
        with self._store.write_lock():
            self._changed = changed
            self._remote = remote

    def client_rooms(
        self, live: Mapping[ConnectionId, ClientSession]
    ) -> dict[ConnectionId, str]:
        """Resolve observed contacts under the inventory caller's store lock.

        These are local participant scopes, never clicks or delegated reads.
        The indexes live for exactly this snapshot, including lease checks.
        """
        windows = ContactWindows(
            self._store, live, self._outside, self._terminals, self._places
        )

        def resolve(scope: Scope) -> str | None:
            if not self._eligible(scope, live):
                return None
            window = windows.window(scope)
            return self._location(window)[0] if window else None

        return self._participants.client_rooms(live, resolve)

    def placements(self, layout_id: str) -> dict[str, str]:
        """Snapshot local residents only for a matching, confirmed layout."""
        with self._store.write_lock():
            if not layout_id or layout_id != self._places.layout_id:
                return {}
            return self._participants.placements(self.room_for)

    def status(self, scope: Scope) -> RoomStatus:
        """Report remote observations only after resolving the local caller."""
        with self._store.write_lock():
            # Status announces presence. Check the previous record before the
            # announcement can replace its identity or add an observed address.
            if scope.reader_identity is not None:
                if not self._eligible(scope, self._clients.live_sessions()):
                    return RoomStatus(room_id=None, local=())
                self._lifecycle.identify(
                    scope.connection_id, scope.reader_identity, scope.client_host
                )
            self.observe(scope)
            room = self.room_for(scope)
            if not room:
                return RoomStatus(room_id=None, local=())
            return RoomStatus(
                room_id=room,
                local=self._participants.roster(room, self.room_for),
                remote=self._remote(self._places.layout_id, room),
            )
