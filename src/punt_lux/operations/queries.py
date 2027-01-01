"""QueryOperations — Hub-authoritative reads plus proxied display facts."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, cast, final

from punt_lux.operations.composition_boundary import CompositionBoundary
from punt_lux.operations.display_facts import DisplayFactProxy
from punt_lux.operations.display_state_proxy import DisplayStateProxy
from punt_lux.operations.frame_visibility_proxy import FrameVisibilityProxy
from punt_lux.operations.room_access import UNPLACED
from punt_lux.operations.room_reads import RoomReads
from punt_lux.operations.scene_listing import SceneListing
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.inspect_scope import HUB_ONLY, InspectScope
from punt_lux.wire.operations.query_errors import RecentErrors
from punt_lux.wire.operations.query_events import RecentEvents
from punt_lux.wire.operations.query_inspection import (
    InspectedElement,
    SceneInspection,
)

if TYPE_CHECKING:
    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.operations.client_listing import ClientListing
    from punt_lux.operations.display_port import DisplayPort
    from punt_lux.operations.room_access import RoomAuthority
    from punt_lux.wire.model import Element as WireElement
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.operations.display_state import DisplayStateSnapshot
    from punt_lux.wire.operations.query_clients import ClientList
    from punt_lux.wire.operations.query_scenes import SceneList

__all__ = ["QueryOperations"]


@final
class QueryOperations:
    """Answer read queries from the Hub, proxying only the display's own facts."""

    _display: HubDisplay
    _port: DisplayPort
    _facts: DisplayFactProxy
    _scenes: SceneListing
    _clients: ClientListing
    _rooms: RoomReads
    __slots__ = ("_clients", "_display", "_facts", "_port", "_rooms", "_scenes")

    def __new__(
        cls,
        display: HubDisplay,
        port: DisplayPort,
        clients: ClientListing,
        rooms: RoomAuthority = UNPLACED,
    ) -> Self:
        self = super().__new__(cls)
        self._display = display
        self._port = port
        self._facts = DisplayFactProxy(port)
        self._scenes = SceneListing(display, FrameVisibilityProxy(port))
        self._clients = clients
        self._rooms = RoomReads(display, rooms)
        return self

    @property
    def rooms(self) -> RoomReads:
        """Return the local Room reader."""
        return self._rooms

    def inspect_scene(
        self, scene_id: str, scope: Scope, facts: InspectScope = HUB_ONLY
    ) -> SceneInspection | OpError:
        """Return a scene's element tree read from ``HubDisplay``, never the replica."""
        sid = CompositionBoundary.compose_or_reject(
            lambda: SceneId(ConnectionScopedId.compose(scope.connection_id, scene_id))
        )
        if isinstance(sid, OpError):
            return sid
        if sid not in self._display.all_scene_ids():
            return OpError(code="not_found", reason=f"scene {scene_id!r} not found")
        # Domain elements are structurally the wire Element (PY-TS-12 bridge).
        elements = [
            self._inspect(cast("WireElement", root))
            for root in self._display.scene_roots(sid)
        ]
        geometry = self._facts.facts(str(sid), facts)
        return SceneInspection(
            scene_id=scene_id,
            elements=elements,
            geometry=geometry,
            quarantine=self._scenes.quarantine_info(sid),
        )

    def list_scenes(self, facts: InspectScope = HUB_ONLY) -> SceneList:
        """List every scene and frame; delegates to :class:`SceneListing`."""
        return self._scenes.read(facts)

    def list_clients(self) -> ClientList:
        """List Hub sessions with each declared identity and age."""
        return self._clients.read()

    @staticmethod
    def local_id_of(scene_id: SceneId | str) -> str:
        """Return the caller's own label for a store key, composed or not."""
        return SceneListing.local_id_of(scene_id)

    def list_recent_events(self, count: int) -> RecentEvents | OpError:
        """Return the display's recent interactions, proxied over one connection."""
        payload = self._port.query("list_recent_events", {"count": count}).resolve()
        if isinstance(payload, OpError):
            return payload
        return RecentEvents.from_payload(payload)

    def list_errors(self, count: int) -> RecentErrors | OpError:
        """Return the display's recent errors, proxied over one connection."""
        payload = self._port.query("list_errors", {"count": count}).resolve()
        if isinstance(payload, OpError):
            return payload
        return RecentErrors.from_payload(payload)

    def display_state(self, scope: Scope) -> DisplayStateSnapshot | OpError:
        """Return the caller's own widget/frame state, proxied over one connection."""
        return DisplayStateProxy(self._port).snapshot(scope)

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
