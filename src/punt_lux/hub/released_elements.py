"""ReleasedElements — the elements an absent owner held, keyed by its pending frame."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from punt_lux.hub.scene_contents import SceneContents
    from punt_lux.hub.scene_presentation import ScenePresentationRegistry
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.element import Element
    from punt_lux.wire.model.ids import ElementId, SceneId

__all__ = ["ReleasedElements"]


@final
class ReleasedElements:
    """Remember which elements of a frame's scenes its departed owner held.

    The memory holds the element objects, not ownership: it names what the owner
    may take back on its return and never answers who owns an element. Holding
    the object lets the return tell an element that survived the lapse from one
    removed and recreated under the same id. An entry lives only
    as long as the frame's pending removal.
    """

    _frames: ScenePresentationRegistry
    _scenes: SceneContents
    _by_frame: dict[str, dict[SceneId, Mapping[ElementId, Element]]]
    __slots__ = ("_by_frame", "_frames", "_scenes")

    def __new__(cls, frames: ScenePresentationRegistry, scenes: SceneContents) -> Self:
        self = super().__new__(cls)
        self._frames = frames
        self._scenes = scenes
        self._by_frame = {}
        return self

    def remember(self, frame_ids: Sequence[str], connection_id: ConnectionId) -> None:
        """Add what ``connection_id`` owns in each frame's scenes to that frame's entry.

        One departure asks the scenes for the connection's elements once and
        groups the recorded scenes by frame in one pass, however many frames
        the connection left, and not at all when it left none.
        """
        if not frame_ids:
            return
        owned = self._scenes.elements_owned_by(connection_id)
        scenes_of = self._frames.scenes_by_frame(frame_ids)
        for frame_id in frame_ids:
            held = self._by_frame.setdefault(frame_id, {})
            for scene_id in scenes_of[frame_id]:
                held[scene_id] = {**held.get(scene_id, {}), **owned.get(scene_id, {})}

    def take(self, frame_id: str) -> Mapping[SceneId, Mapping[ElementId, Element]]:
        """Return and drop what ``frame_id`` remembers; empty if nothing."""
        return self._by_frame.pop(frame_id, {})

    def forget(self, frame_id: str) -> None:
        """Drop what ``frame_id`` remembers; a no-op if nothing."""
        self._by_frame.pop(frame_id, None)
