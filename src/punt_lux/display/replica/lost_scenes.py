"""The scenes whose Hub is gone."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.wire.model.identity import HubScopedKey

if TYPE_CHECKING:
    from punt_lux.display.replica.frame import Frame
    from punt_lux.wire.model.identity import HubId

__all__ = ["LostScenes"]


@final
class LostScenes:
    """Which scenes are unavailable until their Hub returns (DES-165).

    Only what a frame holds is asked about, and every scene a Hub shows is
    recovered, so no removal path has to say a scene left.
    """

    _keys: set[HubScopedKey]
    __slots__ = ("_keys",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._keys = set()
        return self

    def lose(self, hub: HubId, scene_id: str) -> None:
        """Note that ``hub``, which holds ``scene_id``, is gone."""
        self._keys.add(HubScopedKey(hub, scene_id))

    def recover(self, hub: HubId, scene_id: str) -> None:
        """Note that ``hub`` has shown ``scene_id`` again."""
        self._keys.discard(HubScopedKey(hub, scene_id))

    def holds(self, hub: HubId, scene_id: str) -> bool:
        """Return whether ``scene_id`` of ``hub`` is unavailable."""
        return HubScopedKey(hub, scene_id) in self._keys

    def any_in(self, frame: Frame) -> bool:
        """Return whether any scene ``frame`` holds is unavailable."""
        return any(self.holds(frame.hub, scene_id) for scene_id in frame.scenes)
