"""Read a local Room directly from the authoritative Hub store."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.operations.public_scene import PublicScene
from punt_lux.wire.model.id_separator import ID_SEPARATOR
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.room_frames import FrameInspection, RoomFrame, RoomFrames

if TYPE_CHECKING:
    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.operations.room_access import PlacedFrame, RoomAuthority
    from punt_lux.wire.model.ids import SceneId
    from punt_lux.wire.model.scope import Scope

_UNAVAILABLE = OpError(code="not_found", reason="frame unavailable")


@final
class RoomReads:
    """Check placement at admission and again before releasing a projection."""

    __slots__ = ("_authority", "_store")
    _authority: RoomAuthority
    _store: HubDisplay

    def __new__(cls, store: HubDisplay, authority: RoomAuthority) -> Self:
        self = super().__new__(cls)
        self._store = store
        self._authority = authority
        return self

    def listing(self, scope: Scope) -> RoomFrames | OpError:
        """List only the caller's placed frames with live content."""
        with self._store.write_lock():
            access = self._authority.snapshot(scope)
            if access is None:
                return _UNAVAILABLE
            grants = {p.frame_id: p.generation for p in access.frames}
            live = self._store.frames.readable_scenes(grants)
            frames = [
                self._summary(placed, scenes)
                for placed in access.frames
                if (scenes := live.get(placed.frame_id))
            ]
            result = RoomFrames(frames=frames)
            if access != self._authority.snapshot(scope):
                return _UNAVAILABLE
            return (
                result
                if live == self._store.frames.readable_scenes(grants)
                else _UNAVAILABLE
            )

    def inspect(self, frame_id: str, scope: Scope) -> FrameInspection | OpError:
        """Resolve the supplied ID only within the caller's current grant."""
        with self._store.write_lock():
            access = self._authority.snapshot(scope)
            if access is None:
                return _UNAVAILABLE
            for placed in access.frames:
                if placed.public_id != frame_id:
                    continue
                scenes = self._scenes(placed)
                if not scenes:
                    return _UNAVAILABLE
                result = FrameInspection(
                    **self._summary(placed, scenes).model_dump(),
                    scenes=[
                        PublicScene.read(sid, self._store.scene_roots(sid))
                        for sid in scenes
                    ],
                )
                if (
                    access == self._authority.snapshot(scope)
                    and self._scenes(placed) == scenes
                ):
                    return result
                break
            return _UNAVAILABLE

    def _scenes(self, placed: PlacedFrame) -> list[SceneId]:
        live = self._store.frames.readable_scenes({placed.frame_id: placed.generation})
        return live.get(placed.frame_id, [])

    def _summary(self, placed: PlacedFrame, scenes: list[SceneId]) -> RoomFrame:
        held = self._store.frames.presentation_for(scenes[0])
        if held.provenance is None:
            raise RuntimeError("unattributed frame passed the read gate")
        return RoomFrame(
            frame_id=placed.public_id,
            title=held.frame_title
            or held.title
            or placed.frame_id.rpartition(ID_SEPARATOR)[2],
            scene_ids=tuple(str(sid).rpartition(ID_SEPARATOR)[2] for sid in scenes),
            minimized=placed.minimized,
            provenance=held.provenance,
        )
