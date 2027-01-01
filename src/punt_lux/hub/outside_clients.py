"""An outside agent's explicitly placed window is distinct from its output."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.hub.frame_lifecycle import FrameLifecycle
    from punt_lux.hub.hub_clients import HubClientRegistry
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.frame_generation import FrameGeneration
    from punt_lux.wire.model.ids import SceneId
    from punt_lux.wire.model.room_placement import RoomPlacement


@final
class OutsideClients:
    """Bind one window per outside client. Service windows stay independent."""

    _frames: FrameLifecycle
    _clients: HubClientRegistry
    _anchors: dict[ConnectionId, tuple[str, FrameGeneration, float]]
    __slots__ = ("_anchors", "_clients", "_frames")

    def __new__(cls, frames: FrameLifecycle, clients: HubClientRegistry) -> Self:
        self = super().__new__(cls)
        self._frames = frames
        self._clients = clients
        self._anchors = {}
        return self

    def place(self, frame: str, scene: SceneId, decision: RoomPlacement) -> None:
        """Bind the first explicitly placed window with no terminal parent."""
        if not decision.user_placed or self._frames.presentation_for(scene).origin:
            return
        owner = ConnectionScopedId.from_composed(frame).connection_id
        client = self._clients.live_sessions().get(owner)
        if not client or not client.identity:
            return
        if client.identity.kind in ("cli", "mcp-session") and not self.window(owner):
            self._anchors[owner] = frame, decision.generation, client.connected_at

    def window(self, owner: ConnectionId) -> str:
        """Return the live anchor, empty after departure, close or replacement."""
        if owner not in self._anchors:
            return ""
        frame, generation, start = self._anchors[owner]
        client = self._clients.live_sessions().get(owner)
        if (
            client
            and client.connected_at == start
            and self._frames.generation_of(frame) == generation
            and self._frames.has_content(frame)
        ):
            return frame
        del self._anchors[owner]
        return ""

    def names(self, room: str, lookup: Callable[[str], str | None]) -> list[str]:
        """List the outside clients placed in this Room, dropping stale bindings."""
        names: list[str] = []
        for owner in tuple(self._anchors):
            if lookup(self.window(owner)) == room:
                identity = self._clients.identity_of(owner)
                if identity:
                    names.append(identity.name)
        return names
