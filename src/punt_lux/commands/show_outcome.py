"""``show outcome`` -- read what became of a show the caller sent."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, final

from punt_lux.commands._faults import render_fault
from punt_lux.commands._result import CommandResult
from punt_lux.wire.model.owner_counts import ShowRequestId
from punt_lux.wire.operations import OpError

if TYPE_CHECKING:
    from punt_lux.wire.operations import Scope
    from punt_lux.wire.ops import Ctx, FrameOps

__all__ = ["ShowOutcomeRequest", "show_outcome"]


@final
@dataclass(frozen=True, slots=True)
class ShowOutcomeRequest:
    """The command context, the show request asked about, and the asking scope."""

    ctx: Ctx[FrameOps]
    request: ShowRequestId
    scope: Scope

    @classmethod
    def of(cls, ctx: Ctx[FrameOps], nonce: str, number: int, scope: Scope) -> Self:
        """Build the request for the show an owner process sent as (nonce, number)."""
        return cls(ctx, ShowRequestId(nonce=nonce, number=number), scope)


@final
class ShowOutcomeCommand:
    """Ask the Hub for the final answer about one show request."""

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    async def execute(self, request: ShowOutcomeRequest) -> dict[str, object] | OpError:
        """Read the outcome and return the typed answer."""
        ops, asked, scope = request.ctx.ops, request.request, request.scope
        return await asyncio.to_thread(
            ops.show_outcome, asked.nonce, asked.number, scope=scope
        )

    async def __call__(self, request: ShowOutcomeRequest) -> CommandResult:
        """Run :meth:`execute` and render its answer into the shared envelope."""
        result = await self.execute(request)
        if isinstance(result, OpError):
            return render_fault(result)
        return CommandResult(
            text=f"{result['outcome']}:{request.request.nonce}:{request.request.number}",
            json_data=result,
        )


show_outcome: ShowOutcomeCommand = ShowOutcomeCommand()
