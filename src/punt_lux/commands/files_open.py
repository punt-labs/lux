"""``files open`` -- show a folder or file in the Files window."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Self, final

from punt_lux.commands._faults import render_error
from punt_lux.commands._result import CommandResult
from punt_lux.wire.operations.common import OpError

if TYPE_CHECKING:
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.operations.files_requests import OpenFilesRequest
    from punt_lux.wire.operations.files_results import FilesOpened
    from punt_lux.wire.ops import Ctx
    from punt_lux.wire.ops.files import FilesOps


@final
class FilesOpenCommand:
    """Show a folder or file in the Files window."""

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    async def execute(
        self,
        ctx: Ctx[FilesOps],
        request: OpenFilesRequest | OpError,
        *,
        scope: Scope,
    ) -> FilesOpened | OpError:
        """Open the path and return what was shown."""
        return await asyncio.to_thread(ctx.ops.open_files, request, scope=scope)

    async def __call__(
        self,
        ctx: Ctx[FilesOps],
        request: OpenFilesRequest | OpError,
        *,
        scope: Scope,
    ) -> CommandResult:
        """Run :meth:`execute` and say what was shown."""
        result = await self.execute(ctx, request, scope=scope)
        if isinstance(result, OpError):
            return render_error(result)
        return CommandResult(
            text=result.told(),
            json_data=result.model_dump(mode="json"),
        )


files_open: FilesOpenCommand = FilesOpenCommand()
