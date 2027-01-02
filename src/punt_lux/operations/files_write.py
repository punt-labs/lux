"""Authorize a single Files write without giving the daemon a general Room seat."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, final

from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.operations.common import OpError

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.hub.files_maintenance import FilesMaintenance
    from punt_lux.operations.room_requests import RoomAccess, RoomRequest
    from punt_lux.wire.model.frame_generation import FrameGeneration
    from punt_lux.wire.model.scene_presentation import ScenePresentation
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.operations.render import RenderRequest
    from punt_lux.wire.operations.scene_results import SceneShown

_DENIED = OpError(code="rejected", reason="Files window unavailable")


@dataclass(frozen=True, slots=True)
class _FilesOffer:
    """Check the window declaration and resolve its single source of authority."""

    scope: Scope
    request: RenderRequest
    presentation: ScenePresentation

    def matches(self, files: FilesMaintenance) -> bool:
        local = self.request.scene_id
        return (
            files.valid(local)
            and self.presentation.frame_id == local
            and self.presentation.ending.end_action == "owner"
            and not (self.scope.launch and self.request.files_permit)
        )

    def authority(
        self, access: RoomAccess, scene: SceneId
    ) -> RoomRequest | OpError | None:
        """Retain a delegated permit or verify a click without consuming it."""
        if self.request.files_permit:
            return access.provider_request(self.scope, self.request.files_permit)
        if self.scope.launch and not access.store.launches.permits(
            self.scope, scene, scene
        ):
            return _DENIED
        return None


@final
@dataclass(frozen=True, slots=True)
class FilesWrite:
    """Retain the exact showing across decode and recheck the listener at commit."""

    access: RoomAccess
    scope: Scope
    scene: SceneId
    generation: FrameGeneration
    was_live: bool
    permit: RoomRequest | None

    @classmethod
    def begin(
        cls, access: RoomAccess, scope: Scope, request: RenderRequest
    ) -> Self | OpError:
        """Remember the exact showing when admitting a creation or refresh."""
        store = access.store
        offer = _FilesOffer(scope, request, request.presentation())
        with store.write_lock():
            if not store.files.authentic(scope) or not offer.matches(store.files):
                return _DENIED
            scene = SceneId(
                ConnectionScopedId.compose(scope.connection_id, request.scene_id)
            )
            permit = offer.authority(access, scene)
            if isinstance(permit, OpError):
                return permit
            live = store.frames.has_content(scene)
            allowed = store.files.bound(scene) if live else bool(permit or scope.launch)
            if not allowed:
                return _DENIED
            generation = store.frames.generation_of(scene)
            return cls(access, scope, scene, generation, live, permit)

    def install(self, show: Callable[[], SceneShown | OpError]) -> SceneShown | OpError:
        """Only a valid launch or the requesting user's permit may create."""
        store = self.access.store
        with store.write_lock():
            if not self._current():
                return _DENIED
            result = self._commit(show)
            if not isinstance(result, OpError):
                store.files.bind(self.scene)
            return result

    def _current(self) -> bool:
        """Require listener proof and the same window lifetime after decode."""
        store = self.access.store
        if not store.files.authentic(self.scope):
            return False
        if store.frames.generation_of(self.scene) != self.generation:
            return False
        if store.frames.has_content(self.scene) != self.was_live:
            return False
        return not self.was_live or store.files.bound(self.scene)

    def _commit(self, show: Callable[[], SceneShown | OpError]) -> SceneShown | OpError:
        if self.permit:
            return self.permit.commit(
                self.permit.request_id, lambda: self._permitted(show)
            )
        if self.scope.launch or self.was_live:
            return show()
        return _DENIED

    def _permitted(
        self, show: Callable[[], SceneShown | OpError]
    ) -> SceneShown | OpError:
        if (
            self.was_live
            and self.permit
            and self.access.source.frame_room(self.scene) != self.permit.room
        ):
            return _DENIED
        return show()
