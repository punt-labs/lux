"""``terminal launcher remove`` -- take an added launcher off the list."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Self, final

from punt_lux.commands._faults import render_error
from punt_lux.commands._result import CommandResult
from punt_lux.wire.operations.addressed_host import AddressedHost
from punt_lux.wire.operations.common import OpError

if TYPE_CHECKING:
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.operations.launcher_requests import RemoveLauncherRequest
    from punt_lux.wire.operations.menu_results import Ok
    from punt_lux.wire.ops import Ctx
    from punt_lux.wire.ops.launchers import LauncherOps


@final
class TerminalLauncherRemoveCommand:
    """Remove a launcher that was added at runtime."""

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    async def execute(
        self,
        ctx: Ctx[LauncherOps],
        request: RemoveLauncherRequest | OpError,
        *,
        scope: Scope,
    ) -> Ok | OpError:
        """Remove the launcher and return the outcome."""
        return await asyncio.to_thread(ctx.ops.remove_launcher, request, scope=scope)

    async def __call__(
        self,
        ctx: Ctx[LauncherOps],
        request: RemoveLauncherRequest | OpError,
        *,
        scope: Scope,
    ) -> CommandResult:
        """Run :meth:`execute` and render its outcome into the shared envelope."""
        if isinstance(request, OpError):
            return render_error(request)
        result = await self.execute(ctx, request, scope=scope)
        if isinstance(result, OpError):
            return render_error(result)
        removed = AddressedHost(request.host).on(request.name)
        return CommandResult(
            text=f"removed {removed}", json_data={"name": request.name}
        )


terminal_launcher_remove: TerminalLauncherRemoveCommand = (
    TerminalLauncherRemoveCommand()
)
