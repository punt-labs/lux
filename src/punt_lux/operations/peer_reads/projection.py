"""Read a local Room directly from the authoritative Hub store."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from punt_lux.operations.public_scene import PublicScene
from punt_lux.wire.model.id_separator import ID_SEPARATOR
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.room_frames import FrameInspection, RoomFrame, RoomFrames

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.hub.room_snapshot import PlacedFrame, RoomFrameSnapshot
    from punt_lux.wire.model.ids import SceneId

_UNAVAILABLE = OpError(code="not_found", reason="frame unavailable")


@final
@dataclass(frozen=True, slots=True)
class Projection:
    """Check placement at admission and again before releasing a projection."""

    _store: HubDisplay
    _snapshot: Callable[[], RoomFrameSnapshot | None]

    def grant(self) -> RoomFrameSnapshot | None:
        """Sample the current visit without holding the lock across an RPC."""
        with self._store.write_lock():
            return self._snapshot()

    def current(self, access: RoomFrameSnapshot, ids: set[str]) -> bool:
        """Recheck even time-based expiry before handing bytes to the link."""
        with self._store.write_lock():
            if access != self._snapshot():
                return False
            grants = {p.frame_id: p.generation for p in access.frames}
            live = self._store.frames.readable_scenes(grants)
            return ids <= {p.public_id for p in access.frames if live.get(p.frame_id)}

    def listing(self) -> RoomFrames | OpError:
        """List only the caller's placed frames with live content."""
        with self._store.write_lock():
            access = self._snapshot()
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
            if access != self._snapshot():
                return _UNAVAILABLE
            return (
                result
                if live == self._store.frames.readable_scenes(grants)
                else _UNAVAILABLE
            )

    def inspect(self, frame_id: str) -> FrameInspection | OpError:
        """Resolve the supplied ID only within the caller's current grant."""
        with self._store.write_lock():
            access = self._snapshot()
            if access is None:
                return _UNAVAILABLE
            placed = access.lookup(frame_id)
            if placed is None or not (scenes := self._scenes(placed)):
                return _UNAVAILABLE
            summary = self._summary(placed, scenes)
            snapshots = [
                PublicScene.from_roots(sid, self._store.scene_roots(sid))
                for sid in scenes
            ]
        result = summary.inspected([scene.read() for scene in snapshots])
        with self._store.write_lock():
            if (
                not access.retains(placed, self._snapshot())
                or self._scenes(placed) != scenes
            ):
                return _UNAVAILABLE
            return result

    def _scenes(self, placed: PlacedFrame) -> list[SceneId]:
        live = self._store.frames.readable_scenes({placed.frame_id: placed.generation})
        return live.get(placed.frame_id, [])

    def _summary(self, placed: PlacedFrame, scenes: list[SceneId]) -> RoomFrame:
        held = self._store.frames.recorded(scenes[0])
        if held.provenance is None:
            raise RuntimeError("unattributed frame passed the read gate")
        names = self._names(scenes)
        title = (
            held.frame_title
            or held.title
            or placed.frame_id.rpartition(ID_SEPARATOR)[2]
        )
        return RoomFrame(
            frame_id=placed.public_id,
            title=names.get(title, title),
            scene_ids=tuple(names.values()),
            minimized=placed.minimized,
            provenance=held.provenance,
        )

    def _names(self, scenes: list[SceneId]) -> dict[str, str]:
        """Resolve generated terminal names without loading other scenes' roots."""
        names: dict[str, str] = {}
        for sid in scenes:
            local = str(sid).rpartition(ID_SEPARATOR)[2]
            roots = (
                self._store.scene_roots(sid) if local.startswith("terminal-") else ()
            )
            names[local] = PublicScene.name(sid, roots)
        return names
