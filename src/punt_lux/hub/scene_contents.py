"""SceneContents — what the frame store asks of the scenes it frames."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from punt_lux.hub.owner import Owner
    from punt_lux.wire.model.ids import SceneId

__all__ = ["SceneContents"]


@runtime_checkable
class SceneContents(Protocol):
    """The scenes' elements, as a frame's lifecycle needs to read and re-own them."""

    def holds_roots(self, scene_id: SceneId) -> bool:
        """Return whether ``scene_id`` holds any root element."""
        ...

    def adopt(self, scene_id: SceneId, owner: Owner) -> None:
        """Make ``owner`` own every live element of ``scene_id`` that has no owner."""
        ...
