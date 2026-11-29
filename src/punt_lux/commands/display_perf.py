"""``display perf`` -- return how smoothly the Display painted recently."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Self, final

from punt_lux.commands._faults import render_fault
from punt_lux.commands._result import CommandResult
from punt_lux.wire.operations import OpError

if TYPE_CHECKING:
    from punt_lux.wire.operations.display_perf import DisplayPerf
    from punt_lux.wire.ops import Ctx
    from punt_lux.wire.ops.display_perf import DisplayPerfOps

__all__ = ["display_perf"]


@final
class DisplayPerfCommand:
    """Return the Display's frame-smoothness readout, proxied over one connection."""

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    async def execute(self, ctx: Ctx[DisplayPerfOps]) -> DisplayPerf | OpError:
        """Return the typed readout, or the display's fault."""
        return await asyncio.to_thread(ctx.ops.get_display_perf)

    async def __call__(self, ctx: Ctx[DisplayPerfOps]) -> CommandResult:
        """Run :meth:`execute` and render its outcome into the shared envelope."""
        result = await self.execute(ctx)
        if isinstance(result, OpError):
            return render_fault(result)
        return CommandResult(
            text=result.to_text(), json_data=result.model_dump(mode="json")
        )


display_perf: DisplayPerfCommand = DisplayPerfCommand()
