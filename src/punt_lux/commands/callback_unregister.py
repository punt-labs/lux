"""``callback unregister`` -- withdraw one of the caller's menu callbacks.

The text is ``"unregistered:<callback_id>"`` whether or not the entry was there:
either way the caller no longer has it.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Self, final

from punt_lux.commands._faults import render_error
from punt_lux.commands._result import CommandResult
from punt_lux.wire.operations import Ok, OpError

if TYPE_CHECKING:
    from punt_lux.wire.operations import Scope
    from punt_lux.wire.operations.callbacks import UnregisterCallbackRequest
    from punt_lux.wire.ops import CallbackRegisterOps, Ctx


@final
class CallbackUnregisterCommand:
    """Withdraw the caller's menu callback and push the updated bar."""

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    async def execute(
        self,
        ctx: Ctx[CallbackRegisterOps],
        request: UnregisterCallbackRequest | OpError,
        *,
        scope: Scope,
    ) -> Ok | OpError:
        """Withdraw ``request`` for the caller's scope and return the outcome."""
        return await asyncio.to_thread(
            ctx.ops.unregister_callback, request, scope=scope
        )

    async def __call__(
        self,
        ctx: Ctx[CallbackRegisterOps],
        request: UnregisterCallbackRequest | OpError,
        *,
        scope: Scope,
    ) -> CommandResult:
        """Run :meth:`execute` and render its outcome into the shared envelope."""
        if isinstance(request, OpError):
            return render_error(request)
        result = await self.execute(ctx, request, scope=scope)
        if isinstance(result, OpError):
            return render_error(result)
        return CommandResult(
            text=f"unregistered:{request.callback_id}",
            json_data={"callback_id": request.callback_id},
        )


callback_unregister: CallbackUnregisterCommand = CallbackUnregisterCommand()
