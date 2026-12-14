"""SceneContents — what the frame store asks of the scenes it frames."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from punt_lux.hub.owner import Owner
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.ids import ElementId, SceneId

__all__ = ["SceneContents"]


@runtime_checkable
class SceneContents(Protocol):
    """The scenes' elements, as a frame's lifecycle needs to read and re-own them."""

    def holds_roots(self, scene_id: SceneId) -> bool:
        """Return whether ``scene_id`` holds any root element."""
        ...

    def owned_elements(
        self, scene_id: SceneId, connection_id: ConnectionId
    ) -> frozenset[ElementId]:
        """Return the elements of ``scene_id`` that ``connection_id`` owns."""
        ...

    def adopt(
        self, scene_id: SceneId, element_ids: frozenset[ElementId], owner: Owner
    ) -> None:
        """Make ``owner`` own each of ``element_ids`` that is live and unowned."""
        ...
