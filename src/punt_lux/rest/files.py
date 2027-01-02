"""The route that opens a path in the Files window."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Self, final

from fastapi import APIRouter

from punt_lux.commands import Ctx as CommandCtx
from punt_lux.commands.files_open import files_open
from punt_lux.rest.identity import CallerIdentity, OwningScope
from punt_lux.wire.operations.files_requests import OpenFilesRequest
from punt_lux.wire.operations.files_results import (
    FilesCheckouts,
    FilesOpened,
    FilesScenes,
)

if TYPE_CHECKING:
    from punt_lux.operations import Operations
    from punt_lux.rest.status import HttpErrorMap
    from punt_lux.wire.ops.files import FilesOps

__all__ = ["FilesRoutes"]


@final
class FilesRoutes:
    """``POST /files/open``, for a caller the Hub has identified."""

    _ops: Operations
    _errors: HttpErrorMap
    _router: APIRouter
    __slots__ = ("_errors", "_ops", "_router")

    def __new__(cls, ops: Operations, errors: HttpErrorMap) -> Self:
        self = super().__new__(cls)
        self._ops = ops
        self._errors = errors
        router = APIRouter(tags=["files"])
        router.add_api_route(
            "/files/open", self.open_files, methods=["POST"], name="open_files"
        )
        router.add_api_route("/files/scenes", self.files_scenes, methods=["GET"])
        router.add_api_route("/files/checkouts", self.files_checkouts, methods=["GET"])
        self._router = router
        return self

    @property
    def router(self) -> APIRouter:
        """The router to mount on the app."""
        return self._router

    def files_scenes(self, scope: OwningScope) -> FilesScenes:
        """Read just the registered provider's own IDs."""
        return self._errors.respond(self._ops.files_scenes(scope=scope))

    def files_checkouts(self, scope: OwningScope) -> FilesCheckouts:
        """Read only locally enabled checkout roots."""
        return self._errors.respond(self._ops.files_checkouts(scope=scope))

    def open_files(
        self,
        request: OpenFilesRequest,
        scope: OwningScope,
        identity: CallerIdentity,
    ) -> FilesOpened:
        """Show a folder or file in the Files window."""
        ctx: CommandCtx[FilesOps] = CommandCtx(ops=self._ops, identity=identity)
        return self._errors.respond(
            asyncio.run(files_open.execute(ctx, request, scope=scope))
        )
