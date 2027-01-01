"""SceneDeparture — the one path a scene takes out of a frame.

An empty push, a re-push under a new frame, a Hub's manifest (or death), a
closed tab and the close of an unavailable frame each take a scene out;
:class:`SceneEviction` settles the frame left.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.replica.lost_scenes import LostScenes
from punt_lux.display.replica.offline_ends import OfflineEnds
from punt_lux.display.replica.purge_sweep import PurgeSweep
from punt_lux.display.replica.scene_eviction import SceneEviction

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.replica.frame import Frame
    from punt_lux.display.replica.frame_book import FrameBook
    from punt_lux.display.replica.frame_disposer import FrameDisposer
    from punt_lux.display.replica.owner_facts_cache import OwnerFactsStore
    from punt_lux.wire.model import RemoteEventHandlerInvocation, SceneMessage
    from punt_lux.wire.model.identity import HubScopedKey

__all__ = ["SceneDeparture"]


@final
class SceneDeparture:
    """Drops scenes from the frames holding them, in their own Hub's scope."""

    _book: FrameBook
    _eviction: SceneEviction
    _sweep: PurgeSweep
    _lost: LostScenes
    _ends: OfflineEnds
    __slots__ = ("_book", "_ends", "_eviction", "_lost", "_sweep")

    def __new__(
        cls, book: FrameBook, owner_facts: OwnerFactsStore, disposer: FrameDisposer
    ) -> Self:
        self = super().__new__(cls)
        self._book = book
        self._eviction = SceneEviction(book, owner_facts, disposer)
        self._sweep = PurgeSweep(book, self)
        self._lost = LostScenes()
        self._ends = OfflineEnds()
        return self

    @property
    def ends(self) -> OfflineEnds:
        """Return the close requests that outlive a Hub connection."""
        return self._ends

    def of_empty_push(self, key: HubScopedKey, msg: SceneMessage) -> None:
        """Drop the scene an empty push named; its frame takes the push's word."""
        self._ends.removed(key, msg)
        self._eviction.from_holder(key, msg.frame_owner_facts, msg.frame_scope_label)

    def from_other_frame(self, frame: Frame, key: HubScopedKey) -> None:
        """Take ``key`` out of any frame but ``frame`` that owns it.

        ``frame`` already holds the scene, so the move loses nothing.
        """
        old_frame = self._book.frame_of_hub_scene(key)
        if old_frame is not None and old_frame is not frame:
            self._eviction.from_frame(old_frame, key.local, None, "moved")

    def of_dismissal(self, frame: Frame, scene_id: str) -> None:
        """Drop a scene whose tab the user closed."""
        self._eviction.from_frame(frame, scene_id, None)

    def of_close(
        self, frame: Frame, emit: Callable[[RemoteEventHandlerInvocation], None]
    ) -> None:
        """Act on a frame's close button: ask its Hub through ``emit``.

        An unavailable frame has no Hub to ask, so it is dropped here.
        """
        if not self._lost.any_in(frame):
            emit(frame.end_request())
            return
        self._ends.close(frame)
        for scene_id in list(frame.scene_order):
            self.of_dismissal(frame, scene_id)

    def of_purge(self, frame: Frame, scene_id: str) -> None:
        """Drop an orphan of a dead or reconnected Hub; its frame is lost."""
        self._book.purging(frame, scene_id)
        self._eviction.from_frame(frame, scene_id, None, "purged")

    @property
    def lost(self) -> LostScenes:
        """The scenes unavailable until their Hub returns."""
        return self._lost

    @property
    def sweep(self) -> PurgeSweep:
        """The sweep that drops every scene a Hub's manifest or death orphans."""
        return self._sweep
