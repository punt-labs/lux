"""HeldScenes — scene contents in which every scene holds a root."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.hub.owner import Owner
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.element import Element
    from punt_lux.wire.model.ids import ElementId, SceneId

__all__ = ["HeldScenes"]


@final
class HeldScenes:
    """Report every scene as holding a root, so a frame is never empty."""

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    def holds_roots(self, scene_id: SceneId) -> bool:
        """Return True: the scene is never empty."""
        _ = scene_id
        return True

    def elements_owned_by(
        self, connection_id: ConnectionId
    ) -> Mapping[SceneId, Mapping[ElementId, Element]]:
        """Return no elements: the scenes hold nothing to re-own."""
        _ = connection_id
        return {}

    def adopt(
        self, scene_id: SceneId, held: Mapping[ElementId, Element], owner: Owner
    ) -> None:
        """Own nothing, so there is nothing to re-own."""
        _ = (scene_id, held, owner)
