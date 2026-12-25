"""``terminal launcher ls`` -- list one machine's launchers."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Self, final

from punt_lux.commands._faults import render_error
from punt_lux.commands._result import CommandResult
from punt_lux.wire.operations.addressed_host import AddressedHost
from punt_lux.wire.operations.common import OpError

if TYPE_CHECKING:
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.operations.launcher_requests import ListLaunchersRequest
    from punt_lux.wire.operations.launcher_results import LauncherList
    from punt_lux.wire.ops import Ctx
    from punt_lux.wire.ops.launchers import LauncherOps


@final
class TerminalLauncherLsCommand:
    """List the launchers, their file and its problems."""

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    async def execute(
        self,
        ctx: Ctx[LauncherOps],
        request: ListLaunchersRequest | OpError,
        *,
        scope: Scope,
    ) -> LauncherList | OpError:
        """Return the list the addressed machine's daemon holds."""
        return await asyncio.to_thread(ctx.ops.list_launchers, request, scope=scope)

    async def __call__(
        self,
        ctx: Ctx[LauncherOps],
        request: ListLaunchersRequest | OpError,
        *,
        scope: Scope,
    ) -> CommandResult:
        """Run :meth:`execute` and render one line per launcher."""
        result = await self.execute(ctx, request, scope=scope)
        if isinstance(result, OpError):
            return render_error(result)
        named = None if isinstance(request, OpError) else request.host
        text = "\n".join(result.lines(AddressedHost(named)))
        return CommandResult(text=text, json_data=result.model_dump(mode="json"))


terminal_launcher_ls: TerminalLauncherLsCommand = TerminalLauncherLsCommand()
