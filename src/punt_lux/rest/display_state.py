"""The display-state route -- the caller's own widget and frame state, over REST.

Split from :mod:`punt_lux.rest.display` (one concern, one module): this is the one
display read scoped to the caller's own connection, so it resolves an owning
scope where the other display routes only need an identity.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Self, final

from fastapi import APIRouter

from punt_lux.commands import Ctx as CommandCtx
from punt_lux.commands.display_state_get import display_state_get as state_get_command
from punt_lux.rest.identity import CallerIdentity, OwningScope
from punt_lux.wire.operations import DisplayStateSnapshot

if TYPE_CHECKING:
    from punt_lux.operations import Operations
    from punt_lux.rest.route_deps import RouteDeps
    from punt_lux.rest.status import HttpErrorMap
    from punt_lux.wire.ops.display_state import DisplayStateOps

__all__ = ["DisplayStateRoutes"]


@final
class DisplayStateRoutes:
    """The one route: the caller's own widget/frame state, proxied."""

    _ops: Operations
    _errors: HttpErrorMap
    _router: APIRouter
    __slots__ = ("_errors", "_ops", "_router")

    def __new__(cls, deps: RouteDeps) -> Self:
        self = super().__new__(cls)
        self._ops = deps.ops
        self._errors = deps.errors
        router = APIRouter(tags=["display"])
        router.add_api_route("/display/state", self.get_display_state, methods=["GET"])
        self._router = router
        return self

    @property
    def router(self) -> APIRouter:
        """The router to mount on the app."""
        return self._router

    def get_display_state(
        self, identity: CallerIdentity, scope: OwningScope
    ) -> DisplayStateSnapshot:
        """Return the caller's own widget/frame state, proxied (DES-086 scoped)."""
        ctx: CommandCtx[DisplayStateOps] = CommandCtx(ops=self._ops, identity=identity)
        result = asyncio.run(state_get_command.execute(ctx, scope=scope))
        return self._errors.respond(result)
