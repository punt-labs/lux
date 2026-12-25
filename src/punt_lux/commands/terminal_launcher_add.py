"""``terminal launcher add`` -- add a launcher and print the table that keeps it."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Self, final

from punt_lux.commands._faults import render_error
from punt_lux.commands._result import CommandResult
from punt_lux.wire.operations.addressed_host import AddressedHost
from punt_lux.wire.operations.common import OpError

if TYPE_CHECKING:
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.operations.launcher_requests import AddLauncherRequest
    from punt_lux.wire.operations.launcher_results import LauncherAdded
    from punt_lux.wire.ops import Ctx
    from punt_lux.wire.ops.launchers import LauncherOps


@final
class TerminalLauncherAddCommand:
    """Add a launcher to the Terminals menu until the daemon stops."""

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    async def execute(
        self,
        ctx: Ctx[LauncherOps],
        request: AddLauncherRequest | OpError,
        *,
        scope: Scope,
    ) -> LauncherAdded | OpError:
        """Add the launcher and return the table that keeps it."""
        return await asyncio.to_thread(ctx.ops.add_launcher, request, scope=scope)

    async def __call__(
        self,
        ctx: Ctx[LauncherOps],
        request: AddLauncherRequest | OpError,
        *,
        scope: Scope,
    ) -> CommandResult:
        """Run :meth:`execute` and say how long it lasts and how to keep it."""
        result = await self.execute(ctx, request, scope=scope)
        if isinstance(result, OpError):
            return render_error(result)
        named = None if isinstance(request, OpError) else request.host
        host = AddressedHost(named)
        text = (
            f"added {host.on(result.name)} until the terminal daemon{host.there} "
            "stops.\n"
            f"To keep it, paste this into {host.on('~/.punt-labs/lux/terminals.toml')}:"
            f"\n\n{result.table}"
        )
        return CommandResult(text=text, json_data=result.model_dump(mode="json"))


terminal_launcher_add: TerminalLauncherAddCommand = TerminalLauncherAddCommand()
