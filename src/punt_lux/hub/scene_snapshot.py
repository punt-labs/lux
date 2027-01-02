"""SceneReader and SceneSnapshot — the store's read side for the replicator.

The replicator must never encode live store elements. A scene root can mutate in
place — a continuous-edit widget applies a field patch, and an ``apply_patch``
that fails clears and rebuilds the element's ``vars`` mid-rollback — so reading
one while the wire encoder walks it tears the encode. ``SceneReader`` hands out a
``SceneSnapshot`` instead: a deep copy of the roots taken under the store read
lock, paired with the presentation to resend them with. The copy is independent
of the store, so the replicator pushes it after the lock is released and the
store lock and the client send lock are never held together.

Deep-copying is faithful because it honours each element's own reduction: an ABC
root's ``__reduce__`` drops the HubDisplay-bound observers and keeps its handlers,
exactly as the Hub-to-Display wire does, and the copy stays the same type, so it
serializes to the identical bytes the live element would have.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.hub.element_index import ElementIndex
    from punt_lux.hub.frame_lifecycle import FrameLifecycle
    from punt_lux.hub.frame_owner_facts import FrameOwnerFactsReader
    from punt_lux.hub.store_lock import StoreLock
    from punt_lux.wire.model.element import Element as WireElement
    from punt_lux.wire.model.frame_generation import FrameGeneration
    from punt_lux.wire.model.ids import SceneId
    from punt_lux.wire.model.scene_presentation import ScenePresentation, ScenePusher

__all__ = ["SceneReader", "SceneSnapshot"]


@final
@dataclass(frozen=True, slots=True)
class SceneSnapshot:
    """A scene copied out of the store, ready to resend without further reads.

    Holds the deep-copied roots and the presentation. An empty scene is pushed
    with no roots to blank its frame — that is how a scene a session left, or one
    an update stripped to nothing, disappears.
    """

    _scene_id: SceneId
    _roots: tuple[WireElement, ...]
    _presentation: ScenePresentation
    _generation: FrameGeneration
    _sent: Callable[[ScenePresentation], None]  # hears a send that did not raise

    @property
    def is_empty(self) -> bool:
        """Whether the scene had no roots — an emptied or departed scene."""
        return not self._roots

    def push(self, sender: ScenePusher, owners: FrameOwnerFactsReader) -> None:
        """Resend the copied scene; an empty scene sends no roots to blank its frame.

        Owner facts are resolved for the frame this snapshot captured, not the
        scene's live frame: a re-show may have moved it since the copy was taken.
        """
        frame_id = self._presentation.frame_id
        self._presentation.push(
            sender,
            self._scene_id,
            self._roots,
            ownership=owners.facts_for_frame(frame_id),
            generation=self._generation,
        )
        self._sent(self._presentation)


@final
class SceneReader:
    """The store's replicator-facing side: locked snapshots, live ids, reclaim.

    Composes the element index, the frame authority, and the store lock.
    ``snapshot`` and ``live_scene_ids`` hold the read lock only long enough to
    copy a scene's state out; ``reclaim_if_rootless`` takes the write lock to
    reclaim a blanked scene's frame once it re-confirms the scene is still
    rootless. Both disciplines live here, in the store, and never escape to the
    replicator that calls them.
    """

    _index: ElementIndex
    _frames: FrameLifecycle
    _lock: StoreLock
    __slots__ = ("_frames", "_index", "_lock")

    def __new__(
        cls,
        index: ElementIndex,
        frames: FrameLifecycle,
        lock: StoreLock,
    ) -> Self:
        self = super().__new__(cls)
        self._index = index
        self._frames = frames
        self._lock = lock
        return self

    def snapshot(self, scene_id: SceneId) -> SceneSnapshot:
        """Copy a scene's roots and presentation out under the read lock."""
        with self._lock.read():
            roots = tuple(deepcopy(r) for r in self._index.scene_roots(scene_id))
            pending = self._frames.presentation_for(scene_id)
            # Another scene may have changed the shared title since this ask.
            # Keep the exact event for acknowledgement, but send current facts.
            presentation = (
                replace(self._frames.recorded(scene_id), worth_a_look=True)
                if pending.worth_a_look
                else pending
            )
            generation = self._frames.generation_of(presentation.frame_id)

        def sent(_presentation: ScenePresentation) -> None:
            self._frames.delivered(scene_id, pending)

        return SceneSnapshot(scene_id, roots, presentation, generation, sent)

    def live_scene_ids(self) -> tuple[SceneId, ...]:
        """Return every scene still holding a non-removed root, read under lock."""
        with self._lock.read():
            return tuple(s for s in self._index.scenes() if self._index.scene_roots(s))

    def reclaim_if_rootless(self, scene_id: SceneId) -> None:
        """Reclaim a blanked scene's frame, but only if it is still rootless.

        Called by the replicator after it blanks an emptied scene. Reclaiming through
        the frame authority's ``forget`` drops the presentation *and* disarms the
        frame's TTL once it empties, so a scene blanked by an ``update`` never strands
        a live deadline the sweep wakes to fire as a no-op. The rootless re-check keeps
        a re-show that landed during the send window — roots and frame reinstalled.
        """
        with self._lock.write():
            if not self._index.scene_roots(scene_id):
                self._frames.forget(scene_id)
