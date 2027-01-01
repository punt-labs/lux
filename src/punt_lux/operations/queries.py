"""QueryOperations — Hub-authoritative reads plus proxied display facts."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, cast, final

from punt_lux.hub.room_snapshot import UNPLACED
from punt_lux.hub.terminal_maintenance import TerminalMaintenance
from punt_lux.operations.composition_boundary import CompositionBoundary
from punt_lux.operations.display_facts import DisplayFactProxy
from punt_lux.operations.display_state_proxy import DisplayStateProxy
from punt_lux.operations.frame_visibility_proxy import FrameVisibilityProxy
from punt_lux.operations.room_reads import RoomReads
from punt_lux.operations.scene_listing import SceneListing
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.inspect_scope import HUB_ONLY, InspectScope
from punt_lux.wire.operations.query_errors import RecentErrors
from punt_lux.wire.operations.query_events import RecentEvents
from punt_lux.wire.operations.query_inspection import (
    InspectedElement,
    SceneInspection,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.operations.client_listing import ClientListing
    from punt_lux.operations.display_port import DisplayPort
    from punt_lux.operations.room_requests import RoomAccess
    from punt_lux.wire.model import Element as WireElement
    from punt_lux.wire.model.ids import SceneId
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.operations.display_state import DisplayStateSnapshot
    from punt_lux.wire.operations.query_clients import ClientList
    from punt_lux.wire.operations.query_scenes import SceneList
    from punt_lux.wire.operations.room_status import RoomStatus

__all__ = ["QueryOperations"]


@final
class QueryOperations:
    """Answer read queries from the Hub, proxying only the display's own facts."""

    _display: HubDisplay
    _port: DisplayPort
    _facts: DisplayFactProxy
    _scenes: SceneListing
    _clients: ClientListing
    _rooms: RoomAccess | None
    _frame_reads: RoomReads
    __slots__ = (
        "_clients",
        "_display",
        "_facts",
        "_frame_reads",
        "_port",
        "_rooms",
        "_scenes",
    )

    def __new__(
        cls,
        display: HubDisplay | RoomReads,
        port: DisplayPort,
        clients: ClientListing,
    ) -> Self:
        self = super().__new__(cls)
        reads = (
            display if isinstance(display, RoomReads) else RoomReads(display, UNPLACED)
        )
        self._display = reads.store
        self._port = port
        self._facts = DisplayFactProxy(port)
        self._scenes = SceneListing(reads.store, FrameVisibilityProxy(port))
        self._clients = clients
        self._rooms = reads.guard
        self._frame_reads = reads
        return self

    @property
    def frame_reads(self) -> RoomReads:
        """Return the local Room reader."""
        return self._frame_reads

    def inspect_scene(
        self, scene_id: str, scope: Scope, facts: InspectScope = HUB_ONLY
    ) -> SceneInspection | OpError:
        """Return a scene's element tree read from ``HubDisplay``, never the replica."""
        sid = CompositionBoundary.scene(scope.connection_id, scene_id)
        if isinstance(sid, OpError):
            return sid
        rooms = self._rooms
        ticket = rooms.begin(scope) if rooms else None
        if isinstance(ticket, OpError):
            return ticket
        missing = OpError(code="not_found", reason=f"scene {scene_id!r} not found")
        with self._display.write_lock():
            if sid not in self._scenes.client_scenes() or (
                rooms and not rooms.readable(scope, sid)
            ):
                return missing
        geometry = self._facts.facts(str(sid), facts)

        def inspect() -> SceneInspection | OpError:
            if sid not in self._scenes.client_scenes() or (
                rooms and not rooms.readable(scope, sid)
            ):
                return missing
            return SceneInspection(
                scene_id=scene_id,
                elements=self._elements(sid),
                geometry=geometry,
                quarantine=self._scenes.quarantine_info(sid),
            )

        return ticket.commit(ticket.request_id, inspect) if ticket else inspect()

    def _elements(self, sid: SceneId) -> list[InspectedElement]:
        # Domain elements are structurally the wire Element (PY-TS-12 bridge).
        return [
            self._inspect(cast("WireElement", root))
            for root in self._display.scene_roots(sid)
        ]

    def scenes_for(
        self, scope: Scope | None, facts: InspectScope
    ) -> SceneList | OpError:
        """Read only frames still assigned to the caller's Room at delivery."""
        rooms = self._rooms
        if rooms is None:
            return self.list_scenes(facts)
        if scope is None:
            return OpError(code="rejected", reason="Room access unavailable")
        if TerminalMaintenance.permits(scope.connection_id):
            return self._scenes.terminal_windows(scope)
        ticket = rooms.begin(scope)
        if isinstance(ticket, OpError):
            return ticket
        return self._scenes.in_room(facts, ticket, rooms, scope)

    def list_scenes(self, facts: InspectScope = HUB_ONLY) -> SceneList:
        """List every scene and frame; delegates to :class:`SceneListing`."""
        return self._scenes.read(facts)

    def room_status(self, scope: Scope) -> RoomStatus:
        """Read membership without contacting the Display."""
        return self._display.rooms.status(scope)

    def observe_origin(self, scope: Scope) -> None:
        """Record a named participant even if it never submits a scene."""
        self._display.rooms.observe(scope)

    def own_session(self, scope: Scope) -> ClientList | OpError:
        """Recheck placement when returning the caller's delivery state."""
        if self._rooms is None:
            return self._clients.delivery(scope.connection_id)
        ticket = self._rooms.begin(scope)
        if isinstance(ticket, OpError):
            return ticket
        return ticket.commit(
            ticket.request_id, lambda: self._clients.delivery(scope.connection_id)
        )

    def list_clients(self) -> ClientList:
        """List Hub sessions with each declared identity and age."""
        return self._clients.read()

    def global_read[T](self, read: Callable[[], T]) -> T | OpError:
        """Refuse unpartitioned Hub inventories on Room-scoped client APIs."""
        if self._rooms is not None:
            return OpError(code="rejected", reason="Global inventory unavailable")
        return read()

    @staticmethod
    def local_id_of(scene_id: SceneId | str) -> str:
        """Return the caller's own label for a store key, composed or not."""
        return SceneListing.local_id_of(scene_id)

    def list_recent_events(self, count: int) -> RecentEvents | OpError:
        """Return the display's recent interactions, proxied over one connection."""
        if self._rooms is not None:
            return OpError(
                code="rejected", reason="Display events lack Room attribution"
            )
        payload = self._port.query("list_recent_events", {"count": count}).resolve()
        if isinstance(payload, OpError):
            return payload
        return RecentEvents.from_payload(payload)

    def list_errors(self, count: int) -> RecentErrors | OpError:
        """Return the display's recent errors, proxied over one connection."""
        if self._rooms is not None:
            return OpError(
                code="rejected", reason="Display errors lack Room attribution"
            )
        payload = self._port.query("list_errors", {"count": count}).resolve()
        if isinstance(payload, OpError):
            return payload
        return RecentErrors.from_payload(payload)

    def display_state(self, scope: Scope) -> DisplayStateSnapshot | OpError:
        """Return the caller's own widget/frame state, proxied over one connection."""
        return DisplayStateProxy(self._port, self._rooms).snapshot(scope)

    def _inspect(self, element: WireElement) -> InspectedElement:
        """Return an element's resolved state and recurse into its children."""
        children = [
            self._inspect(cast("WireElement", child))
            for child in element.child_elements()
        ]
        return InspectedElement(
            id=element.id,
            kind=element.kind,
            resolved_props=dict(element.resolved_props()),
            children=children,
        )
