"""Which element ids a change dropped, and who has to be told about it.

Split out of :class:`~punt_lux.display.replica.scene_replica.SceneReplica`,
whose own docstring names this as the cross-cutting concern it layers over the
frames. Collecting the ids in a tree, working out which of them no surviving
scene still holds, and calling the Hub back about the difference is one job with
one reason to change; owning the scene graph is another.

Staleness is a claim about *survival*, not about visibility. An id is stale when
no framed scene holds it any more, so a frame the user merely put away keeps
every one of its ids alive — which is why closing a frame drains this Display's
own queued interactions directly rather than through :meth:`StaleIds.notify`,
and why :meth:`StaleIds.notify_frame` exists beside it (DES-065 R8).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.replica.element_walk import SceneTreeWalk
from punt_lux.display.replica.retired_elements import RetiredCause, RetiredElements
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Sequence

    from punt_lux.display.replica.frame import Frame
    from punt_lux.display.replica.frame_book import FrameBook
    from punt_lux.wire.model import SceneMessage
    from punt_lux.wire.model.identity import HubId

__all__ = ["OnSceneReplacedFn", "StaleIds"]

type OnSceneReplacedFn = Callable[[RetiredElements], None]


@final
class StaleIds:
    """Report the element ids a change retired, to whoever asked to be told."""

    _book: FrameBook
    _on_scene_replaced: OnSceneReplacedFn
    _walk: SceneTreeWalk
    __slots__ = ("_book", "_on_scene_replaced", "_walk")

    def __new__(cls, book: FrameBook, on_scene_replaced: OnSceneReplacedFn) -> Self:
        self = super().__new__(cls)
        self._book = book
        self._on_scene_replaced = on_scene_replaced
        self._walk = SceneTreeWalk()
        return self

    def in_tree(self, elements: Sequence[object]) -> set[str]:
        """Return every element id in ``elements``, recursing containers.

        An element with no id — a separator — contributes nothing. It cannot be
        addressed, so it can be neither stale to the Hub nor the target of a
        queued interaction, and carrying an empty string through either path
        only puts a name on the wire that names nothing.
        """
        ids: set[str] = set()
        for elem in elements:
            ids.update(self._walk.collect_ids(elem))
        ids.discard("")
        return ids

    def notify_frame(self, frame: Frame) -> list[str]:
        """Report and return the ids no surviving scene holds after ``frame`` went.

        Each of the frame's scenes reports its own, so a retired element is named
        in the Hub and scene it was in.
        """
        stale: list[str] = []
        for scene_id, scene in frame.scenes.items():
            key = HubScopedKey(frame.hub, scene_id)
            stale.extend(self.notify(key, self.in_tree(scene.elements), "frame_closed"))
        return stale

    def dropped_by(self, msg: SceneMessage, old_scene: SceneMessage) -> set[str]:
        """Return the ids ``msg`` no longer carries that ``old_scene`` did."""
        return self.in_tree(old_scene.elements) - self.in_tree(msg.elements)

    def notify(
        self, scene: HubScopedKey, candidate_ids: set[str], cause: RetiredCause
    ) -> list[str]:
        """Report and return the candidates of ``scene`` no surviving scene holds.

        Survivor-aware, so replacing one scene never reports an id another scene
        of the same Hub still shows: the ids are the Hub's, not one tree's.
        """
        stale = candidate_ids - self._surviving(scene.hub)
        if stale:
            orphaned = stale - self._surviving_anywhere()
            self._on_scene_replaced(
                RetiredElements(scene, frozenset(stale), frozenset(orphaned), cause)
            )
        return list(stale)

    def _surviving_anywhere(self) -> set[str]:
        """Return every element id held by a framed scene of any Hub."""
        return self._ids_of(self._book.framed_scenes())

    def _surviving(self, hub: HubId) -> set[str]:
        """Return every element id held by a framed scene of ``hub`` still stored.

        Another Hub's scene holding the same id is no survivor: its elements are
        not the ones the retired interactions were aimed at.
        """
        return self._ids_of(self._book.framed_scenes_of(hub))

    def _ids_of(self, scenes: Iterable[SceneMessage]) -> set[str]:
        """Return every element id in ``scenes``."""
        ids: set[str] = set()
        for scene in scenes:
            ids |= self.in_tree(scene.elements)
        return ids
