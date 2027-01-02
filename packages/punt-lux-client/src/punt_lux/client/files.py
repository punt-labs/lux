"""The ``client.files.*`` verbs: show a folder or file in the Files window."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Self, final

from punt_lux.client._rest_files import _FilesRestOps
from punt_lux.wire.operations.files_requests import OpenFilesRequest

if TYPE_CHECKING:
    from punt_lux.client._rest_transport import _RestTransport
    from punt_lux.wire.operations import OpError, Scope
    from punt_lux.wire.operations.files_results import (
        FilesCheckouts,
        FilesOpened,
        FilesScenes,
    )

__all__ = ["FilesAccessor"]


@final
class FilesAccessor:
    """Open paths in the Files window, over the session's REST leg."""

    _ops: _FilesRestOps
    _scope: Scope
    __slots__ = ("_ops", "_scope")

    def __new__(cls, ops: _FilesRestOps, scope: Scope) -> Self:
        """Bind the accessor to the Files wire method and the caller's scope."""
        self = super().__new__(cls)
        self._ops = ops
        self._scope = scope
        return self

    @classmethod
    def over(cls, rest: _RestTransport, scope: Scope) -> Self:
        """Build the accessor over the REST transport a client composes."""
        return cls(_FilesRestOps(rest.http, rest.headers), scope)

    async def scenes(self) -> FilesScenes | OpError:
        """Read this Files provider's bound scene IDs."""
        return await asyncio.to_thread(self._ops.scenes)

    async def checkouts(self) -> FilesCheckouts | OpError:
        """Read the enabled local checkouts reported by connected clients."""
        return await asyncio.to_thread(self._ops.checkouts)

    async def open(self, path: str) -> FilesOpened | OpError:
        """Show the folder or file at ``path``, a full path or one starting ``~``."""
        request = OpenFilesRequest.parse(path)
        return await asyncio.to_thread(self._ops.open_files, request, scope=self._scope)
