"""Check a service window's private grant under the Hub store lock."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, final, runtime_checkable

from punt_lux.hub.callback_ports import CallbackListener
from punt_lux.hub.terminal_maintenance import TerminalMaintenance
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId

if TYPE_CHECKING:
    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.wire.model.frame_generation import FrameGeneration
    from punt_lux.wire.model.ids import SceneId
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.operations.scene_results import SceneShown


@runtime_checkable
class WindowListener(CallbackListener, Protocol):
    """Bind maintenance rights to the socket that received the launch."""

    def grant_patch(
        self, scene: str, frame: str, generation: FrameGeneration
    ) -> str: ...

    def accepts_patch(
        self, scene: str, frame: str, generation: FrameGeneration, key: str
    ) -> bool: ...


@final
@dataclass(frozen=True, slots=True)
class WindowRights:
    """Require proof for each launched scene, independently of visible selection."""

    store: HubDisplay
    scope: Scope

    def service_show(self, scene: SceneId) -> bool:
        """Separate a fresh menu action from an existing window refresh."""
        if self.scope.files_session or self.store.files.serves(
            self.scope.connection_id
        ):
            return False
        return bool(self.scope.launch) or self.allows(scene)

    def grant(self, scene: SceneId, frame: str, shown: SceneShown) -> SceneShown:
        """Return a credential only to the service that redeemed the user click."""
        if not self.scope.launch or self.store.files.bound(scene):
            return shown
        listener = self.store.rooms.control_listener(self.scope)
        if not isinstance(listener, WindowListener) or not shown.frame_generation:
            return shown
        key = listener.grant_patch(shown.scene_id, frame, shown.frame_generation)
        return shown.model_copy(update={"patch_key": key})

    def patch(self, scene: SceneId, key: str) -> bool:
        """Require the same listener, scene and live showing for every update."""
        listener = self.store.rooms.control_listener(self.scope)
        if not isinstance(listener, WindowListener):
            return False
        frames = self.store.frames
        frame = frames.presentation_for(scene).frame_id
        if not self.store.launches.maintains(self.scope, frame, scene):
            return False
        local = ConnectionScopedId.from_composed(scene).local_id
        generation = frames.generation_of(frame)
        return listener.accepts_patch(local, frame, generation, key) and scene in (
            frames.readable_scenes({frame: generation}).get(frame, [])
        )

    def replacement(self, scene: SceneId, frame: str) -> bool:
        """Check both the old scene and the destination of a replacement."""
        return self.allows(scene) and self.frame(frame)

    def allows(self, scene: SceneId) -> bool:
        """Leave ordinary scenes and authenticated Files to their own checks."""
        held = self.store.frames.presentation_for(scene)
        if not held.launch_seat or self.store.files.bound(scene):
            return True
        if self.scope.provenance == "in_process":
            return True
        name = ConnectionScopedId.from_composed(scene)
        if name.connection_id != self.scope.connection_id:
            return False
        listener = self.store.rooms.control_listener(self.scope)
        if not isinstance(listener, WindowListener):
            return False
        generation = self.store.frames.generation_of(held.frame_id)
        return any(
            listener.accepts_patch(name.local_id, held.frame_id, generation, key)
            for key in self.scope.window_keys
        )

    def owns(self, frame: str) -> bool:
        """Recognize a caller's own frame, excluding reports and Files windows."""
        try:
            owner = ConnectionScopedId.from_composed(frame).connection_id
        except ValueError:
            return False
        return owner == self.scope.connection_id and not any(
            self.store.files.bound(scene)
            for scene in self.store.frames.scenes_in_frame(frame)
        )

    def matches_end(self, frame: str) -> bool:
        """Check a close condition under the same store lock as the removal."""
        notice = self.scope.owner_end
        if notice is None:
            return True
        try:
            target = ConnectionScopedId.compose(
                self.scope.connection_id, notice.frame_id
            )
        except ValueError:
            return False
        return (
            target == frame
            and self.store.frames.generation_of(frame) == notice.generation
        )

    def frame(self, frame: str) -> bool:
        """Authorize a frame operation only when every showing is covered."""
        return all(self.allows(sid) for sid in self.store.frames.scenes_in_frame(frame))

    def clear(self, target: SceneId | None) -> bool:
        """Check all affected windows before clearing any of them."""
        if target is None:
            return self.scope.owner_end is None and self._clear_all()
        frame = self.store.frames.presentation_for(target).frame_id
        if not self.matches_end(frame):
            return False
        # The authenticated helper has already checked its canonical window
        # under this lock. Its menu launch never issues an app patch key.
        if TerminalMaintenance.permits(self.scope.connection_id):
            return self.owns(frame)
        return self.allows(target)

    def _clear_all(self) -> bool:
        return all(
            self.allows(sid)
            for sid in self.store.live_scene_ids()
            if self.store.frames.presentation_for(sid).launch_seat
            and ConnectionScopedId.from_composed(sid).connection_id
            == self.scope.connection_id
        )
