"""Send the owning Hub only the newest placement of each live showing."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.replica.frame_contents import FrameContents
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.room_placement import RoomPlacement

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.replica import Frame, SceneReplica
    from punt_lux.display.tiling.place_memory import PlaceMemory
    from punt_lux.wire.model import RemoteEventHandlerInvocation


@final
class RoomUpdates:
    """Publish assignments independently of screen selection and paint order."""

    _scenes: SceneReplica
    _emit: Callable[[RemoteEventHandlerInvocation], None]
    _sent: dict[HubScopedKey, tuple[frozenset[int], RoomPlacement]]
    __slots__ = ("_emit", "_scenes", "_sent")

    def __new__(
        cls, scenes: SceneReplica, emit: Callable[[RemoteEventHandlerInvocation], None]
    ) -> Self:
        self = super().__new__(cls)
        self._scenes = scenes
        self._emit = emit
        self._sent = {}
        return self

    def reconcile(self, memory: PlaceMemory) -> None:
        """Forget disconnected replicas so their next arrival resends current state."""
        live: dict[HubScopedKey, tuple[frozenset[int], RoomPlacement]] = {}
        ends = self._scenes.departure.ends
        ends.retry()
        for frame in self._scenes.all_frames():
            if not frame.scene_order or self._scenes.departure.lost.any_in(frame):
                continue
            if ends.reconcile(frame, self._emit):
                continue
            key = HubScopedKey(frame.hub, frame.frame_id)
            owners = frozenset(frame.owner_fds)
            held = self._sent.get(key)
            prior = held[1] if held and held[0] == owners else None
            live[key] = owners, self._publish(key, frame, memory, prior)
        self._sent = live

    def _publish(
        self,
        key: HubScopedKey,
        frame: Frame,
        memory: PlaceMemory,
        prior: RoomPlacement | None,
    ) -> RoomPlacement:
        scene = frame.scenes[frame.scene_order[0]]
        generation = scene.frame_generation
        room = memory.assigned(key)
        manual = memory.user_placed(key)
        layout_id = memory.layout_for(key, docked=frame.is_docked)
        if frame.is_docked and (
            scene.launch_seat or FrameContents.of(frame).holds_terminal
        ):
            room = ""
        if (
            prior
            and prior.layout_id == layout_id
            and prior.user_placed == manual
            and prior.matches(generation, room, minimized=frame.is_docked)
        ):
            return prior
        decision = RoomPlacement(
            generation=generation,
            layout_id=layout_id,
            serial=time.monotonic_ns(),
            room=room,
            minimized=frame.is_docked,
            user_placed=manual,
        )
        self._emit(decision.event(key.local, scene.id, key.hub.wire_token))
        return decision
