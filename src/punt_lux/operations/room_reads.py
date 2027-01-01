"""Room reads with optional direct access to authenticated peers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from punt_lux.operations.peer_reads.projection import Projection
from punt_lux.wire.operations.common import OpError

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.hub.room_snapshot import RoomAuthority
    from punt_lux.operations.peer_reads.exchange import PeerReads
    from punt_lux.operations.room_requests import RoomAccess
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.operations.room_frames import FrameInspection, RoomFrames


@final
@dataclass(frozen=True, slots=True)
class RoomReads:
    """Read local placements by default. Never wait on peers under the store lock."""

    store: HubDisplay
    authority: RoomAuthority
    peers: PeerReads | None = None
    guard: RoomAccess | None = None

    def _authorized[T](self, scope: Scope, read: Callable[[], T]) -> T | OpError:
        if self.guard is None:
            return read()
        ticket = self.guard.begin(scope)
        unavailable = OpError(code="not_found", reason="frame unavailable")
        if isinstance(ticket, OpError):
            return unavailable
        result = read()
        current = ticket.commit(ticket.request_id, lambda: True)
        return unavailable if isinstance(current, OpError) else result

    def listing(self, scope: Scope) -> RoomFrames | OpError:
        """Combine summaries only for the same uninterrupted visit."""
        return self._authorized(scope, lambda: self._listing(scope))

    def _listing(self, scope: Scope) -> RoomFrames | OpError:
        local = Projection(self.store, lambda: self.authority.snapshot(scope))
        if self.peers is None or not self._sharing(scope):
            return local.listing()
        return self.peers.listing(scope, local)

    def inspect(self, frame_id: str, scope: Scope) -> FrameInspection | OpError:
        """Route a scoped ID only to the publishing Hub."""
        return self._authorized(scope, lambda: self._inspect(frame_id, scope))

    def _inspect(self, frame_id: str, scope: Scope) -> FrameInspection | OpError:
        local = Projection(self.store, lambda: self.authority.snapshot(scope))
        if self.peers is None or not self._sharing(scope):
            return local.inspect(frame_id)
        return self.peers.inspect(scope, local, frame_id)

    def _sharing(self, scope: Scope) -> bool:
        if self.guard is None:
            return True
        layout = self.store.rooms.layout_for(scope)
        return bool(layout and self.peers and self.peers.roster(layout))
