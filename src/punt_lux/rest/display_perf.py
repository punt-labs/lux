"""The display-perf route -- how smoothly the Display painted, proxied over REST.

Split from :mod:`punt_lux.rest.display` (one concern, one module): a frame-timing
readout, not one of the display's configuration facts.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Self, final

from fastapi import APIRouter

from punt_lux.commands import Ctx as CommandCtx
from punt_lux.commands.display_perf import display_perf as perf_command
from punt_lux.rest.identity import CallerIdentity
from punt_lux.wire.operations.display_perf import DisplayPerf

if TYPE_CHECKING:
    from punt_lux.operations import Operations
    from punt_lux.rest.route_deps import RouteDeps
    from punt_lux.rest.status import HttpErrorMap
    from punt_lux.wire.ops.display_perf import DisplayPerfOps

__all__ = ["DisplayPerfRoutes"]


@final
class DisplayPerfRoutes:
    """The one route: the Display's frame-smoothness readout."""

    _ops: Operations
    _errors: HttpErrorMap
    _router: APIRouter
    __slots__ = ("_errors", "_ops", "_router")

    def __new__(cls, deps: RouteDeps) -> Self:
        self = super().__new__(cls)
        self._ops = deps.ops
        self._errors = deps.errors
        router = APIRouter(tags=["display"])
        router.add_api_route("/display/perf", self.get_display_perf, methods=["GET"])
        self._router = router
        return self

    @property
    def router(self) -> APIRouter:
        """The router to mount on the app."""
        return self._router

    def get_display_perf(self, identity: CallerIdentity) -> DisplayPerf:
        """Return how smoothly the display painted over its last minute."""
        ctx: CommandCtx[DisplayPerfOps] = CommandCtx(ops=self._ops, identity=identity)
        return self._errors.respond(asyncio.run(perf_command.execute(ctx)))
