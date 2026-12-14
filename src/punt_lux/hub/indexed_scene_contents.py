"""IndexedSceneContents — scene contents read from the Hub's element stores."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from punt_lux.hub.element_index import ElementIndex
    from punt_lux.hub.owner import Owner
    from punt_lux.hub.owner_tracker import OwnerTracker
    from punt_lux.wire.model.ids import SceneId

__all__ = ["IndexedSceneContents"]


@final
class IndexedSceneContents:
    """Read which scenes hold roots and re-own their elements from the Hub's stores."""

    _index: ElementIndex
    _owners: OwnerTracker
    __slots__ = ("_index", "_owners")

    def __new__(cls, index: ElementIndex, owners: OwnerTracker) -> Self:
        self = super().__new__(cls)
        self._index = index
        self._owners = owners
        return self

    def holds_roots(self, scene_id: SceneId) -> bool:
        """Return whether ``scene_id`` holds any root element."""
        return bool(self._index.scene_roots(scene_id))

    def adopt(self, scene_id: SceneId, owner: Owner) -> None:
        """Make ``owner`` own every live element of ``scene_id`` that has no owner.

        An element another connection claimed keeps its owner. The caller holds
        the store lock.
        """
        self._owners.adopt(scene_id, self._index.element_ids(scene_id), owner)
