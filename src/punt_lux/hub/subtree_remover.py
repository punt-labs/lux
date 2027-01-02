"""SubtreeRemover — tear a scene-root and its descendants out of Hub storage.

Removal touches four storage collaborators — the element index, the owner
tracker, the root registry, and the child index — and must drop every one for
a subtree in a single install-order walk, or a later ``resolve`` finds an
orphaned descendant the observer cascade already tore down. This class owns
that walk so ``HubDisplay`` stays a facade over the collaborators rather than
carrying the teardown mechanics itself.

Removal paths:

- ``remove_subtree`` — storage-only. The ``update`` remove tool and the
  ABC observer cascade both land here through ``HubDisplay.apply``.
- ``drop_root`` — one scene-root, owned or not (see its own docstring).
- ``recover_report`` — complete a durable revocation after an interrupted walk.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self, final

from punt_lux.kernel.programmer_error import ProgrammerError

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.hub.child_index import ChildIndex
    from punt_lux.hub.element_index import ElementIndex
    from punt_lux.hub.owner_tracker import OwnerTracker
    from punt_lux.hub.root_registry import RootRegistry
    from punt_lux.wire.model import ConnectionId, ElementId, SceneId

__all__ = ["SubtreeRemover"]

logger = logging.getLogger(__name__)


@final
class SubtreeRemover:
    """Drop subtrees from the four Hub storage collaborators in one walk."""

    _index: ElementIndex
    _owners: OwnerTracker
    _roots: RootRegistry
    _children: ChildIndex
    _pending: dict[SceneId, tuple[ElementId, ...]]
    __slots__ = ("_children", "_index", "_owners", "_pending", "_roots")

    def __new__(
        cls,
        index: ElementIndex,
        owners: OwnerTracker,
        roots: RootRegistry,
        children: ChildIndex,
    ) -> Self:
        self = super().__new__(cls)
        self._index = index
        self._owners = owners
        self._roots = roots
        self._children = children
        self._pending = {}
        return self

    def remove_subtree(self, scene_id: SceneId, element_id: ElementId) -> None:
        """Clear the element and every descendant from storage.

        Walks the ``ChildIndex`` in install order and drops each descendant,
        then the element itself, so a later ``resolve`` fails loud rather
        than finding an orphan.
        """
        for descendant_id in self._children.descendants(scene_id, element_id):
            self._drop_storage(scene_id, descendant_id)
        self._drop_storage(scene_id, element_id)

    def drop_root(
        self,
        scene_id: SceneId,
        element_id: ElementId,
        # Attribution for the failure log only.
        connection_id: ConnectionId | None = None,
    ) -> None:
        """Tear down one scene-root; logs and swallows per-root failures.

        An owned root flips ``mark_removed``; an unowned one is torn down
        directly -- its observer cascade would have no owner to route to.
        """
        try:
            root = self._roots.get(scene_id, element_id)
            is_owned = self._owners.get(scene_id, element_id) is not None
            (
                root.mark_removed()
                if root is not None and is_owned
                else self.remove_subtree(scene_id, element_id)
            )
        except ProgrammerError:
            raise
        except Exception:
            logger.exception(
                "drop_root: cleanup failed for root %s in scene %s (conn %s)",
                element_id,
                scene_id,
                connection_id,
            )

    def drop_scene_roots(self, scene_id: SceneId) -> None:
        """Tear down every root of a scene; snapshotted since drop_root mutates it."""
        element_ids = [
            element_id for element_id, _ in self._index.scene_root_items(scene_id)
        ]
        # Attribution for drop_root's failure log only.
        owned_by = self._owners.get
        for element_id in element_ids:
            owner = owned_by(scene_id, element_id)
            connection_id = owner.connection_id if owner else None
            self.drop_root(scene_id, element_id, connection_id)

    def recover_report(self, scene: SceneId, evict: Callable[[SceneId], None]) -> bool:
        """Evict a revoked report. Return whether the caller must finish notification.

        An observer can mark a root removed before dropping its children. Keep
        all handles while visible. Passive reports have no client end actions
        to deliver, so a retry can finish storage cleanup without observers.
        """
        if scene not in self._pending:
            keys = self._index.element_ids(scene)
            if self._evicted(scene, evict, keys):
                return False
            self._pending[scene] = keys
        # A failed retry leaves even already marked roots findable by the sweep.
        for key in self._pending[scene]:
            self._drop_storage(scene, key)
        del self._pending[scene]
        return True

    def _evicted(
        self,
        scene: SceneId,
        evict: Callable[[SceneId], None],
        keys: tuple[ElementId, ...],
    ) -> bool:
        try:
            evict(scene)
        except ProgrammerError:
            raise
        except Exception:
            logger.exception("Revoked report eviction failed; retrying storage cleanup")
            return False
        return not any(self._index.contains(scene, key) for key in keys)

    def _drop_storage(self, scene_id: SceneId, element_id: ElementId) -> None:
        """Drop one element from every storage collaborator. Idempotent."""
        self._index.discard(scene_id, element_id)
        self._owners.discard(scene_id, element_id)
        self._roots.discard(scene_id, element_id)
        self._children.discard(scene_id, element_id)
