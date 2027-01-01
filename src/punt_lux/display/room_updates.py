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
    _sent: dict[HubScopedKey, RoomPlacement]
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
        live: dict[HubScopedKey, RoomPlacement] = {}
        ends = self._scenes.departure.ends
        ends.retry()
        for frame in self._scenes.all_frames():
            if not frame.scene_order or self._scenes.departure.lost.any_in(frame):
                continue
            if ends.reconcile(frame, self._emit):
                continue
            key = HubScopedKey(frame.hub, frame.frame_id)
            room = memory.assigned(key)
            live[key] = self._publish(key, frame, room, manual=memory.user_placed(key))
        self._sent = live

    def _publish(
        self, key: HubScopedKey, frame: Frame, room: str, *, manual: bool
    ) -> RoomPlacement:
        scene = frame.scenes[frame.scene_order[0]]
        generation = scene.frame_generation
        if frame.is_docked and FrameContents.of(frame).holds_terminal:
            room = ""
        prior = self._sent.get(key)
        if (
            prior
            and prior.user_placed == manual
            and prior.matches(generation, room, minimized=frame.is_docked)
        ):
            return prior
        decision = RoomPlacement(
            generation=generation,
            serial=time.monotonic_ns(),
            room=room,
            minimized=frame.is_docked,
            user_placed=manual,
        )
        self._emit(decision.event(key.local, scene.id, key.hub.wire_token))
        return decision
