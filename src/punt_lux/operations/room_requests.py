"""Bind each operation to one uninterrupted stay in a Room."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol, final
from uuid import UUID, uuid4

from punt_lux.hub.click_launches import WindowPermit
from punt_lux.hub.launched_controls import LaunchedControls
from punt_lux.hub.window_rights import WindowRights
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.operations.common import OpError

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.hub.callback_ports import CallbackListener
    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.operations.scene_submission import SceneSubmission
    from punt_lux.wire.model.messages.observer import ObserverMessage
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.model.session_callback import CallbackInvocation
    from punt_lux.wire.operations.scene_results import SceneShown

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
    _files: dict[str, tuple[ConnectionId, RoomRequest, CallbackListener]] = field(
        default_factory=dict[
            str, tuple["ConnectionId", "RoomRequest", "CallbackListener"]
        ],
        init=False,
        compare=False,
        repr=False,
    )

    def provider_request(self, scope: Scope, permit: str) -> RoomRequest | OpError:
        """Only the registered provider may finish this particular open."""
        with self.store.write_lock():
            entry = self._files.get(permit)
            if (
                entry is None
                or entry[0] != scope.connection_id
                or entry[2] is not self.store.files.provider()
                or (
                    scope.provenance != "in_process"
                    and not self.store.files.authentic(scope)
                )
            ):
                return _DENIED
            return entry[1]

    def delegate(self, provider: ConnectionId, ticket: RoomRequest) -> None:
        """Give the provider one commit under the original admission lock."""
        leg = self.store.files.provider()
        if leg is not None:
            self._files[ticket.request_id.hex] = (provider, ticket.child(), leg)

    def retire(self, ticket: RoomRequest) -> None:
        """Retire even a show still decoding when the relay times out."""
        with self.store.write_lock():
            entry = self._files.pop(ticket.request_id.hex, None)
            if entry:
                entry[1].cancel(entry[1].request_id)

    def visit_for(self, scope: Scope) -> tuple[str, int] | None:
        """Sample membership and revision in the same store transaction."""
        with self.store.write_lock():
            room = self.source.room_for(scope)
            return (room, self.source.revision_for(scope)) if room else None

    def controls_for(self, scope: Scope) -> LaunchedControls | None:
        """Remember a socket without granting a Room or choosing a window."""
        listener = self.store.rooms.control_listener(scope)
        return LaunchedControls(self.store, scope, listener) if listener else None

    def event_visit(self, scope: Scope, scene: str) -> tuple[str, int] | None:
        """Reject an event when the source panel no longer shares this seat."""
        with self.store.write_lock():
            if scope.files_session:
                files = self.store.files
                if not files.authentic(scope):
                    return None
                if not scene:
                    # Only the click carrying a one-shot launch reaches this path.
                    return ("", 0)
                if not files.valid(scene):
                    return None
                key = SceneId(ConnectionScopedId.compose(scope.connection_id, scene))
                return self.store.rooms.files_visit(scope, key)
            if scene:
                try:
                    sid = ConnectionScopedId.compose(scope.connection_id, scene)
                except ValueError:
                    return None
                if not self.readable(scope, sid):
                    return None
            return self.visit_for(scope)

    def begin(self, scope: Scope | None) -> RoomRequest | OpError:
        """Capture a fresh request identity and the caller's current stay."""
        with self.store.write_lock():
            if scope is None:
                return _DENIED
            room = self.source.room_for(scope)
            if not room:
                return _DENIED
            return RoomRequest(self, scope, room, self.source.revision_for(scope))

    def delivers(self, invocation: CallbackInvocation) -> bool:
        """Revalidate a user launch independently of the listener's own Room."""
        return self.store.launches.delivers(invocation)

    def begin_show(
        self, scope: Scope, frame: str, scene: str
    ) -> WindowPermit | RoomRequest | OpError:
        """Admit only a show. A click does not grant a general Room visit."""
        try:
            frame_id = ConnectionScopedId.compose(scope.connection_id, frame)
            scene_id = SceneId(ConnectionScopedId.compose(scope.connection_id, scene))
        except ValueError:
            return _DENIED
        permit = self.store.launches.admit(scope, frame_id, scene_id)
        if permit is not None:
            return permit
        return _DENIED if scope.launch else self.begin(scope)

    def show_window(
        self,
        permit: WindowPermit,
        scope: Scope,
        submission: SceneSubmission,
        show: Callable[[], SceneShown | OpError],
    ) -> SceneShown | OpError:
        """Recheck this scene, frame and listener under the install lock."""
        try:
            scoped = submission.scoped(scope.connection_id)
        except ValueError:
            return _DENIED
        with self.store.write_lock():
            frame = scoped.presentation.frame_id
            if not permit.take(scope, frame, scoped.scene_id):
                return _DENIED
            result = show()
            if isinstance(result, OpError):
                return result
            return WindowRights(self.store, scope).grant(scoped.scene_id, frame, result)

    def permits_patch(self, scope: Scope, scene: SceneId, key: str) -> bool:
        """Check only a patch, under the store lock held through the writer call."""
        # A Files window can outlive its listener during the owner grace period.
        if self.store.files.bound(scene):
            return False
        rights = WindowRights(self.store, scope)
        if key:
            return rights.patch(scene, key)
        return rights.allows(scene) and self.readable(scope, scene)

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
        self,
        scope: Scope,
        submission: SceneSubmission,
        show: Callable[[], T],
        *,
        reader: Scope,
    ) -> T | OpError:
        """Protect both ends of a scene replacement under the store lock."""
        try:
            scoped = submission.scoped(scope.connection_id)
        except ValueError:
            return _DENIED
        room = self.source.room_for(reader)
        if not room:
            return _DENIED
        if not self._can_replace(reader, scoped.scene_id):
            return _DENIED
        frame = scoped.presentation.frame_id
        if not WindowRights(self.store, scope).replacement(scoped.scene_id, frame):
            return _DENIED
        new = not self.store.frames.has_content(frame)
        if not new and not self.contains(reader, frame):
            return _DENIED
        result = show()
        if new and not isinstance(result, OpError):
            self.source.inherit(frame, room)
        return result

    def _can_replace(self, reader: Scope, scene: SceneId) -> bool:
        return not self.store.scene_roots(scene) or self.readable(reader, scene)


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

    def child(self) -> RoomRequest:
        """Preserve admission across the provider's own queue and decode."""
        return RoomRequest(self._access, self._scope, self.room, self._revision)

    def provider_scope(self, owner: Scope) -> Scope:
        """Attribute the new frame to this request without giving away its seat."""
        return owner.for_provider(self.room, requester_origin=self._scope.origin)

    def allows(self, message: ObserverMessage) -> bool:
        """Recheck a queued scene event if its panel moved before delivery."""
        scene = message.payload.get("scene_id")
        if message.topic.startswith("scene:") and message.topic.endswith(
            ":quarantined"
        ):
            scene = message.topic.removeprefix("scene:").removesuffix(":quarantined")
        return (
            not isinstance(scene, str)
            or self._access.event_visit(self._scope, scene) == self.visit
        )

    def dispatch[T](self, provider: ConnectionId, send: Callable[[], T]) -> T | OpError:
        """Admit a provider call under the store lock; wait outside this method."""
        with self._access.store.write_lock():
            if not self._pending or self._access.visit_for(self._scope) != self.visit:
                return _DENIED
            self._access.delegate(provider, self)
            return send()

    def install[T](
        self, owner: Scope, submission: SceneSubmission, show: Callable[[], T]
    ) -> T | OpError:
        """Apply the caller's Room check while preserving the provider's ownership."""
        return self.commit(
            self.request_id,
            lambda: self._access.install(owner, submission, show, reader=self._scope),
        )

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
