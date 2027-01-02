"""An outside agent's explicitly placed window is distinct from its output."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.hub.client_session import ClientSession
    from punt_lux.hub.frame_lifecycle import FrameLifecycle
    from punt_lux.hub.hub_clients import HubClientRegistry
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.client_identity import ClientIdentity
    from punt_lux.wire.model.frame_generation import FrameGeneration
    from punt_lux.wire.model.ids import SceneId
    from punt_lux.wire.model.room_placement import RoomPlacement


@final
class OutsideClients:
    """Bind one window per outside client. Service windows stay independent."""

    _frames: FrameLifecycle
    _clients: HubClientRegistry
    _anchors: dict[ConnectionId, tuple[str, FrameGeneration]]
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
        try:
            owner = ConnectionScopedId.from_composed(frame).connection_id
        except ValueError:
            # The Hub's unscoped reports are output only.
            return
        # A detached showing can outlast a CLI lease. Keep the decision for
        # that showing until it closes or its generation changes.
        if not self._held(owner, self._frames.has_content):
            self._anchors[owner] = frame, decision.generation

    def window(self, owner: ConnectionId, reader: ClientIdentity | None = None) -> str:
        """Allow a validated CLI reader to use a surviving window after lease expiry."""
        if reader and reader.kind == "cli" and reader.connection_id == owner:
            return self._held(owner, self._frames.has_content)
        return self.live_window(
            owner, self._clients.live_sessions().get(owner), self._frames.has_content
        )

    def live_window(
        self,
        owner: ConnectionId,
        client: ClientSession | None,
        has_content: Callable[[str], bool],
    ) -> str:
        """Check the live owner and its actual showing against one store read."""
        if not client or not client.identity:
            return ""
        if client.identity.kind not in ("cli", "mcp-session"):
            return ""
        return self._held(owner, has_content)

    def _held(self, owner: ConnectionId, has_content: Callable[[str], bool]) -> str:
        if owner not in self._anchors:
            return ""
        frame, generation = self._anchors[owner]
        if self._frames.generation_of(frame) == generation and has_content(frame):
            return frame
        del self._anchors[owner]
        return ""

    def anchors(self, owner: ConnectionId, frame: str) -> bool:
        """Check a known live showing without another walk over the scene store."""
        return self._anchors.get(owner) == (frame, self._frames.generation_of(frame))
