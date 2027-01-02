"""Route frame removal and frame end to the Hub under the caller's scope."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from fastapi import APIRouter

from punt_lux.rest.identity import NamedReader, OwningScope, ReadingScope
from punt_lux.wire.operations import Ok, OpError
from punt_lux.wire.operations.display_frames import FrameStates
from punt_lux.wire.operations.frame_end import FrameEndResult
from punt_lux.wire.operations.room_frames import FrameInspection, RoomFrames

if TYPE_CHECKING:
    from punt_lux.operations import Operations
    from punt_lux.rest.route_deps import RouteDeps
    from punt_lux.rest.status import HttpErrorMap


__all__ = ["FrameRoutes"]


@final
class FrameRoutes:
    """Routes that remove the caller's own frame's content, or end any frame."""

    _ops: Operations
    _errors: HttpErrorMap
    _router: APIRouter
    __slots__ = ("_errors", "_ops", "_router")

    def __new__(cls, deps: RouteDeps) -> Self:
        self = super().__new__(cls)
        self._ops = deps.ops
        self._errors = deps.errors
        router = APIRouter(tags=["display"])
        router.add_api_route("/frames", self.list_frames, methods=["GET"])
        router.add_api_route(
            "/display/frames", self.display_frames, methods=["GET"], name="list_frames"
        )
        router.add_api_route(
            "/frames/{frame_id:path}", self.inspect_frame, methods=["GET"]
        )
        # A frame's name may hold "/", so the id is matched as a path, not a segment.
        frame = "/display/frames/{frame_id:path}"
        router.add_api_route(f"{frame}/remove", self.remove_frame, methods=["POST"])
        router.add_api_route(f"{frame}/end", self.end_frame, methods=["POST"])
        router.add_api_route(
            "/display/shows/{nonce}/{number}/outcome",
            self.show_outcome,
            methods=["POST"],
        )
        self._router = router
        return self

    @property
    def router(self) -> APIRouter:
        """The router to mount on the app."""
        return self._router

    def remove_frame(self, frame_id: str, scope: OwningScope) -> Ok:
        """Remove the caller's own frame content: tear down its scenes (DES-057/086)."""
        return self._errors.respond(self._ops.remove_frame(frame_id, scope=scope))

    def list_frames(self, scope: NamedReader) -> RoomFrames:
        """List frames in the caller's current Room."""
        return self._errors.respond(self._ops.list_frames(scope=scope))

    def display_frames(self, scope: ReadingScope) -> FrameStates:
        """List the same authorized outputs using display visibility names."""
        if scope is None:
            return self._errors.respond(
                OpError(code="rejected", reason="Room access unavailable")
            )
        result = self._ops.list_frames(scope=scope)
        if isinstance(result, OpError):
            return self._errors.respond(
                OpError(code="rejected", reason="Room access unavailable")
            )
        return result.display_states()

    def inspect_frame(self, frame_id: str, scope: NamedReader) -> FrameInspection:
        """Inspect public content by the Hub ID returned by the listing."""
        return self._errors.respond(self._ops.inspect_frame(frame_id, scope=scope))

    def end_frame(self, frame_id: str, scope: OwningScope) -> FrameEndResult:
        """End a frame as its close button does: run its end action (DES-109)."""
        return self._errors.respond(self._ops.end_frame(frame_id, scope=scope))

    def show_outcome(
        self, nonce: str, number: int, scope: OwningScope
    ) -> dict[str, object]:
        """Read what became of a show the caller sent: its final answer, once."""
        return self._errors.respond(self._ops.show_outcome(nonce, number, scope=scope))
