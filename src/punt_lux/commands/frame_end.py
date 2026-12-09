"""``frame end`` -- run a frame's declared end action, as the Display's close does."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.commands._faults import render_fault
from punt_lux.commands._frame_request import FrameRequest
from punt_lux.commands._result import CommandResult
from punt_lux.wire.operations import OpError

if TYPE_CHECKING:
    from punt_lux.wire.operations.frame_end import FrameEndOutcome, FrameEndResult


@final
class FrameEndCommand:
    """End a frame: the Hub removes its content, or asks the frame's owner to."""

    _LINE: ClassVar[dict[FrameEndOutcome, str]] = {
        "removed": "ended",
        "owner_asked": "asked-owner",
    }

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    async def execute(self, request: FrameRequest) -> FrameEndResult | OpError:
        """End the requested frame and return the typed outcome."""
        ops, frame_id, scope = request.ctx.ops, request.frame_id, request.scope
        return await asyncio.to_thread(ops.end_frame, frame_id, scope=scope)

    async def __call__(self, request: FrameRequest) -> CommandResult:
        """Run :meth:`execute` and render its outcome into the shared envelope."""
        result = await self.execute(request)
        if isinstance(result, OpError):
            return render_fault(result)
        return CommandResult(
            text=f"{self._LINE[result.outcome]}:{request.frame_id}",
            json_data=result.to_dict(),
        )


frame_end: FrameEndCommand = FrameEndCommand()
