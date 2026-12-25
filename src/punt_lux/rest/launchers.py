"""The terminal launcher routes, relayed to a machine's terminal daemon."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Self, final

from fastapi import APIRouter

from punt_lux.commands import Ctx as CommandCtx
from punt_lux.commands.terminal_launcher_add import terminal_launcher_add
from punt_lux.commands.terminal_launcher_ls import terminal_launcher_ls
from punt_lux.commands.terminal_launcher_remove import terminal_launcher_remove
from punt_lux.rest.identity import CallerIdentity, OwningScope
from punt_lux.wire.operations import Ok
from punt_lux.wire.operations.launcher_requests import (
    AddLauncherRequest,
    ListLaunchersRequest,
    RemoveLauncherRequest,
)
from punt_lux.wire.operations.launcher_results import LauncherAdded, LauncherList

if TYPE_CHECKING:
    from punt_lux.operations import Operations
    from punt_lux.rest.status import HttpErrorMap
    from punt_lux.wire.model.client_identity import ClientIdentity
    from punt_lux.wire.ops.launchers import LauncherOps

__all__ = ["LauncherRoutes"]


@final
class LauncherRoutes:
    """Routes over one machine's terminal launchers.

    All three name the caller, ``ls`` included: the Hub relays only for one it
    has identified.
    """

    _ops: Operations
    _errors: HttpErrorMap
    _router: APIRouter
    __slots__ = ("_errors", "_ops", "_router")

    def __new__(cls, ops: Operations, errors: HttpErrorMap) -> Self:
        self = super().__new__(cls)
        self._ops = ops
        self._errors = errors
        router = APIRouter(tags=["terminal"])
        for handler, method, name in (
            (self.add_launcher, "POST", "add_launcher"),
            (self.list_launchers, "GET", "list_launchers"),
            (self.remove_launcher, "DELETE", "remove_launcher"),
        ):
            router.add_api_route(
                "/terminal/launchers", handler, methods=[method], name=name
            )
        self._router = router
        return self

    @property
    def router(self) -> APIRouter:
        """The router to mount on the app."""
        return self._router

    def _ctx(self, identity: ClientIdentity) -> CommandCtx[LauncherOps]:
        return CommandCtx(ops=self._ops, identity=identity)

    def add_launcher(
        self,
        request: AddLauncherRequest,
        scope: OwningScope,
        identity: CallerIdentity,
    ) -> LauncherAdded:
        """Add a launcher, if the user's file allows it."""
        ctx = self._ctx(identity)
        return self._errors.respond(
            asyncio.run(terminal_launcher_add.execute(ctx, request, scope=scope))
        )

    def list_launchers(
        self, scope: OwningScope, identity: CallerIdentity, host: str | None = None
    ) -> LauncherList:
        """Return the launchers and what is wrong with their file."""
        request = ListLaunchersRequest(host=host)
        return self._errors.respond(
            asyncio.run(
                terminal_launcher_ls.execute(self._ctx(identity), request, scope=scope)
            )
        )

    def remove_launcher(
        self,
        name: str,
        scope: OwningScope,
        identity: CallerIdentity,
        host: str | None = None,
    ) -> Ok:
        """Remove a launcher that was added at runtime."""
        request = RemoveLauncherRequest.parse(name, host)
        ctx = self._ctx(identity)
        return self._errors.respond(
            asyncio.run(terminal_launcher_remove.execute(ctx, request, scope=scope))
        )
