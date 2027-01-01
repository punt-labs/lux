"""Bind each operation to one uninterrupted stay in a Room."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol, final
from uuid import UUID, uuid4

from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.operations.common import OpError

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.operations.scene_submission import SceneSubmission
    from punt_lux.wire.model.scope import Scope

__all__ = ["RoomAccess", "RoomRequest", "RoomSource"]

_DENIED = OpError(code="rejected", reason="Room access unavailable")


class RoomSource(Protocol):
    """Trusted placement decisions serialized with writes to the Hub store."""

    def room_for(self, scope: Scope) -> str | None:
        """Resolve the live caller independently of the screen."""
        ...

    def revision_for(self, scope: Scope) -> int:
        """Change on each move, withdrawal or disconnect of this caller."""
        ...

    def frame_room(self, frame_id: str) -> str | None:
        """Return the live assignment, retained for minimized panels."""
        ...

    def inherit(self, frame_id: str, room: str) -> None:
        """Assign a newly installed frame before releasing the store lock."""
        ...


@final
@dataclass(frozen=True, slots=True)
class RoomAccess:
    """Admit requests and check object placement against the same Hub store."""

    store: HubDisplay
    source: RoomSource

    def begin(self, scope: Scope | None) -> RoomRequest | OpError:
        """Capture a fresh request identity and the caller's current stay."""
        with self.store.write_lock():
            if scope is None:
                return _DENIED
            room = self.source.room_for(scope)
            if not room:
                return _DENIED
            return RoomRequest(self, scope, room, self.source.revision_for(scope))

    def contains(self, scope: Scope, frame_id: str) -> bool:
        """Check a frame under the commit lock; two absent Rooms never match."""
        room = self.source.room_for(scope)
        return bool(room) and room == self.source.frame_room(frame_id)

    def readable(self, scope: Scope, scene_id: str) -> bool:
        """Resolve a scene through its current frame even for a multi-tab panel."""
        sid = SceneId(scene_id)
        return bool(self.store.scene_roots(sid)) and self.contains(
            scope, self.store.frames.presentation_for(sid).frame_id
        )

    def install[T](
        self, scope: Scope, submission: SceneSubmission, show: Callable[[], T]
    ) -> T | OpError:
        """Protect both ends of a scene replacement under the store lock."""
        try:
            scoped = submission.scoped(scope.connection_id)
        except ValueError:
            return _DENIED
        room = self.source.room_for(scope)
        if not room:
            return _DENIED
        if self.store.scene_roots(scoped.scene_id) and not self.readable(
            scope, scoped.scene_id
        ):
            return _DENIED
        frame = scoped.presentation.frame_id
        new = not self.store.frames.has_content(frame)
        if not new and not self.contains(scope, frame):
            return _DENIED
        result = show()
        if new and not isinstance(result, OpError):
            self.source.inherit(frame, room)
        return result


@final
@dataclass(slots=True, eq=False)
class RoomRequest:
    """Retain a one-shot request with its continuation, never a reusable client slot."""

    _access: RoomAccess
    _scope: Scope
    room: str
    _revision: int
    request_id: UUID = field(default_factory=uuid4, init=False)
    _pending: bool = field(default=True, init=False)

    @property
    def visit(self) -> tuple[str, int]:
        """Bind queued notifications to the stay that produced them."""
        return self.room, self._revision

    def cancel(self, request_id: UUID) -> bool:
        """Retire only this request, ignoring duplicate or unrelated replies."""
        with self._access.store.write_lock():
            if not self._pending or self.request_id != request_id:
                return False
            self._pending = False
            return True

    def commit[T](self, request_id: UUID, effect: Callable[[], T]) -> T | OpError:
        """Consume once and run a local effect atomically with revalidation."""
        with self._access.store.write_lock():
            source = self._access.source
            if (
                not self.cancel(request_id)
                or source.revision_for(self._scope) != self._revision
                or source.room_for(self._scope) != self.room
            ):
                return _DENIED
            return effect()
