"""IndexedSceneContents — scene contents read from the Hub's element stores."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.hub.element_index import ElementIndex
    from punt_lux.hub.owner import Owner
    from punt_lux.hub.owner_tracker import OwnerTracker
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.element import Element
    from punt_lux.wire.model.ids import ElementId, SceneId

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

    def elements_owned_by(
        self, connection_id: ConnectionId
    ) -> Mapping[SceneId, Mapping[ElementId, Element]]:
        """Return what ``connection_id`` owns, grouped by scene, in one pass.

        An ownership record exists only while its element is installed, so each
        owned id resolves.
        """
        owned = self._owners.owned_by(connection_id)
        return {
            scene_id: self._resolved(scene_id, ids) for scene_id, ids in owned.items()
        }

    def _resolved(
        self, scene_id: SceneId, element_ids: frozenset[ElementId]
    ) -> dict[ElementId, Element]:
        """Return each of ``element_ids`` with the element the scene holds for it."""
        return {eid: self._index.lookup(scene_id, eid) for eid in element_ids}

    def adopt(
        self, scene_id: SceneId, held: Mapping[ElementId, Element], owner: Owner
    ) -> None:
        """Make ``owner`` own each of ``held`` that is live and has no owner.

        An element another connection claimed keeps its owner. One since removed
        is not recorded, and neither is an id recreated since: the scene must
        still hold the very object that was held. The caller holds the store lock.
        """
        self._owners.adopt(scene_id, self._index.retained(scene_id, held), owner)
