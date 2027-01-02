"""``client.frame.*`` -- the noun-grouped Frame accessor over the operation ports."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Self, final

from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.show_outcome_reply import ShowOutcomeReply
from punt_lux.wire.ops import Ctx

if TYPE_CHECKING:
    from punt_lux.wire.model.client_identity import ClientIdentity
    from punt_lux.wire.model.owner_counts import ShowRequestId
    from punt_lux.wire.operations import Ok, Scope
    from punt_lux.wire.operations.frame_end import FrameEndResult
    from punt_lux.wire.operations.room_frames import FrameInspection, RoomFrames
    from punt_lux.wire.operations.show_outcome import ShowOutcome
    from punt_lux.wire.ops.frame import FrameClientOps


@final
class FrameAccessor:
    """Manage this client's display frames."""

    _ctx: Ctx[FrameClientOps]
    _scope: Scope
    __slots__ = ("_ctx", "_scope")

    def __new__(
        cls, ops: FrameClientOps, identity: ClientIdentity, scope: Scope
    ) -> Self:
        """Bind the frame accessor to the ops surface, identity and write scope."""
        self = super().__new__(cls)
        self._ctx = Ctx(ops=ops, identity=identity)
        self._scope = scope
        return self

    async def ls(self) -> RoomFrames | OpError:
        """List current Room outputs, including minimized frames."""
        return await asyncio.to_thread(self._ctx.ops.list_frames, scope=self._scope)

    async def inspect(self, frame_id: str) -> FrameInspection | OpError:
        """Read public contents using an ID returned by ``ls``."""
        return await asyncio.to_thread(
            self._ctx.ops.inspect_frame, frame_id, scope=self._scope
        )

    async def remove(self, frame_id: str) -> Ok | OpError:
        """Remove the caller's own ``frame_id``: tear down its scenes on the Hub."""
        return await asyncio.to_thread(
            self._ctx.ops.remove_frame, frame_id, scope=self._scope
        )

    async def end(self, frame_id: str) -> FrameEndResult | OpError:
        """End ``frame_id`` as the Display's close button does.

        ``frame_id`` is this client's own name for a frame it showed, or any
        frame's Hub id. The Hub runs the frame's declared end action.
        """
        return await asyncio.to_thread(
            self._ctx.ops.end_frame, frame_id, scope=self._scope
        )

    async def show_outcome(self, request: ShowRequestId) -> ShowOutcome | OpError:
        """Ask what became of the show sent as ``request``; the answer is final.

        Asking settles the request: a show that had not arrived is dropped and the
        Hub applies it never, so the owner may safely show again.
        """
        body = await asyncio.to_thread(
            self._ctx.ops.show_outcome,
            request.nonce,
            request.number,
            scope=self._scope,
        )
        return ShowOutcomeReply(body).read()
