"""Read and append over HTTP using the Hub's current local placement."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from fastapi import APIRouter, HTTPException, Request

from punt_lux.rest.identity import OwningScope
from punt_lux.wire.operations.board import BoardPost, LocalBoard

if TYPE_CHECKING:
    from punt_lux.rest.route_deps import RouteDeps


@final
@dataclass(frozen=True, slots=True)
class BoardRoutes:
    """Expose exactly two operations; rows have no mutation endpoint."""

    deps: RouteDeps

    @property
    def router(self) -> APIRouter:
        """Mount the current Room's board without Room or author selectors."""
        router = APIRouter(tags=["board"])
        router.add_api_route("/board", self.board_read, methods=["GET"])
        router.add_api_route("/board", self.board_append, methods=["POST"])
        return router

    @staticmethod
    def _check(request: Request) -> None:
        allowed: set[str] = {"after"} if request.method == "GET" else set()
        if (
            set(request.query_params) - allowed
            or len(request.query_params.getlist("after")) > 1
        ):
            raise HTTPException(422, "Only a single read cursor is accepted")

    def board_read(
        self, request: Request, scope: OwningScope, after: str | None = None
    ) -> LocalBoard:
        """Read the current Room's local entries."""
        self._check(request)
        return self.deps.errors.respond(
            self.deps.ops.board.read(scope=scope, after=after)
        )

    def board_append(
        self, request: Request, post: BoardPost, scope: OwningScope
    ) -> LocalBoard:
        """Append an immutable entry on this Hub."""
        self._check(request)
        return self.deps.errors.respond(self.deps.ops.board.append(post, scope=scope))
