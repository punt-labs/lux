"""SceneContents — what the frame store asks of the scenes it frames."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.hub.owner import Owner
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.element import Element
    from punt_lux.wire.model.ids import ElementId, SceneId

__all__ = ["SceneContents"]


@runtime_checkable
class SceneContents(Protocol):
    """The scenes' elements, as a frame's lifecycle needs to read and re-own them."""

    def holds_roots(self, scene_id: SceneId) -> bool:
        """Return whether ``scene_id`` holds any root element."""
        ...

    def elements_owned_by(
        self, connection_id: ConnectionId
    ) -> Mapping[SceneId, Mapping[ElementId, Element]]:
        """Return what ``connection_id`` owns, grouped by scene, in one pass."""
        ...

    def adopt(
        self, scene_id: SceneId, held: Mapping[ElementId, Element], owner: Owner
    ) -> None:
        """Make ``owner`` own each of ``held`` that is still live and unowned.

        An element counts as live only when the scene still holds that same
        object under the id, so a removed-and-recreated id is not ``held``.
        """
        ...
