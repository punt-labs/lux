"""Group Display queries, state and connection routes in mounting order."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from punt_lux.rest.display import DisplayRoutes
from punt_lux.rest.display_link import DisplayLinkRoutes
from punt_lux.rest.display_perf import DisplayPerfRoutes
from punt_lux.rest.display_state import DisplayStateRoutes

if TYPE_CHECKING:
    from fastapi import APIRouter

    from punt_lux.rest.route_deps import RouteDeps


@final
@dataclass(frozen=True, slots=True)
class DisplayRouters:
    """Compose all routers sharing the Display operation dependencies."""

    deps: RouteDeps

    def build(self) -> tuple[APIRouter, ...]:
        """Keep the original route precedence when mounting the app."""
        return (
            DisplayRoutes(self.deps).router,
            DisplayStateRoutes(self.deps).router,
            DisplayPerfRoutes(self.deps).router,
            DisplayLinkRoutes(self.deps).router,
        )
