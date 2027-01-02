"""Read local Room membership on behalf of a named client."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, final

from punt_lux.commands._faults import render_error
from punt_lux.commands._result import CommandResult
from punt_lux.wire.operations import OpError

if TYPE_CHECKING:
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.operations.room_status import RoomStatus
    from punt_lux.wire.ops import Ctx, SessionOps


@final
class RoomStatusCommand:
    """Show only the Room and roster known by the caller's own Hub."""

    __slots__ = ()

    async def execute(
        self, ctx: Ctx[SessionOps], *, scope: Scope
    ) -> RoomStatus | OpError:
        """Resolve the caller without a Display round trip."""
        return await asyncio.to_thread(ctx.ops.room_status, scope=scope)

    async def __call__(self, ctx: Ctx[SessionOps], *, scope: Scope) -> CommandResult:
        """Render membership or the connection failure."""
        result = await self.execute(ctx, scope=scope)
        if isinstance(result, OpError):
            return render_error(result)
        names = ", ".join(result.local) or "none"
        remote = ", ".join(f"{p.hub_id}/{p.lifetime}" for p in result.remote) or "none"
        return CommandResult(
            text=f"Room: {result.room_id or 'none'}\nLocal: {names}\nRemote: {remote}",
            json_data=result.model_dump(mode="json"),
        )


room_status = RoomStatusCommand()
