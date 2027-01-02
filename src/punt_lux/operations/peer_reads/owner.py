"""Project only this Hub's own authorized outputs for an authenticated peer."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, final

from punt_lux.operations.peer_reads.budget import ReadBudget
from punt_lux.operations.peer_reads.pages import Request
from punt_lux.operations.peer_reads.projection import Projection
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.room_frames import RoomFrames

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.hub.room_snapshot import RoomFrameSnapshot
    from punt_lux.operations.peer_reads.pages import Session


@final
@dataclass(frozen=True, slots=True)
class FrameOwner:
    """The caller Hub vouches for the visit. Only local placement grants outputs."""

    store: HubDisplay
    outputs: Callable[[str, str], RoomFrameSnapshot | None]
    _budget: ReadBudget = field(default_factory=ReadBudget, init=False)

    def respond(self, session: Session, payload: bytes) -> bytes:
        """Return one public chunk, or the same empty denial for every miss.

        Recompute rather than cache a tree. A continuation requires identical
        public bytes and the original non-repeating placement revision.
        """
        request = Request.decode(payload, session)
        with self._budget.reserve(session.hello.instance_id):
            return self._page(session, request)

    def _page(self, session: Session, request: Request) -> bytes:
        ticket = request.ticket
        local = Projection(self.store, lambda: self.outputs(ticket.layout, ticket.room))
        access = local.grant()
        if access is None or access.room_id != ticket.room:
            return b""
        result = local.inspect(ticket.frame) if ticket.frame else local.listing()
        if isinstance(result, OpError):
            return b""
        ids = (
            {f.frame_id for f in result.frames}
            if isinstance(result, RoomFrames)
            else {result.frame_id}
        )
        reply = request.release(
            result.model_dump_json().encode(), access.version_for(ids)
        )
        if not ticket.valid(session) or not local.current(access, ids):
            return b""
        return reply
