"""Validate a close against the showing the caller observed."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.frame_end_outcome import FrameEndRefused
from punt_lux.wire.model.frame_generation import FrameGeneration

if TYPE_CHECKING:
    from punt_lux.hub.frame_generations import FrameGenerations
    from punt_lux.hub.scene_contents import SceneContents
    from punt_lux.hub.scene_presentation import ScenePresentationRegistry
    from punt_lux.wire.model.ids import SceneId


@final
class _CloseAccepted:
    """The close passed every check: ``end_frame`` may now end the frame."""

    __slots__ = ()


type _CloseVerdict = _CloseAccepted | FrameEndRefused


@final
class FrameClosePolicy:
    """Judge a close under the lifecycle's store lock without changing content."""

    _frames: ScenePresentationRegistry
    _scenes: SceneContents
    _generations: FrameGenerations
    __slots__ = ("_frames", "_generations", "_scenes")

    def __new__(
        cls,
        frames: ScenePresentationRegistry,
        scenes: SceneContents,
        generations: FrameGenerations,
    ) -> Self:
        self = super().__new__(cls)
        self._frames = frames
        self._scenes = scenes
        self._generations = generations
        return self

    def current(self, frame_id: str, scenes: list[SceneId]) -> _CloseVerdict:
        """Judge a caller asking to close the current showing."""
        held = self._judge_held(frame_id, scenes, ())
        if isinstance(held, FrameEndRefused):
            return held
        return self._judge_endable(frame_id, scenes)

    def _judge_held(
        self, frame_id: str, scenes: list[SceneId], resend: tuple[SceneId, ...]
    ) -> _CloseVerdict:
        """Return whether the Hub holds content for ``frame_id``. Locked."""
        if not any(map(self._scenes.holds_roots, scenes)):
            return FrameEndRefused(
                frame_id, "the Hub holds no such frame", resend, "no_such_frame"
            )
        return _CloseAccepted()

    def _judge_endable(self, frame_id: str, scenes: list[SceneId]) -> _CloseVerdict:
        """Return whether ``frame_id``'s end action lets it be ended. Locked."""
        if not self._frames.ending_of(frame_id, self._scenes.holds_roots).endable:
            return FrameEndRefused(
                frame_id, "the frame is not endable (end_action none)", tuple(scenes)
            )
        return _CloseAccepted()

    def pressed(
        self,
        frame_id: str,
        scene_id: SceneId,
        generation: FrameGeneration,
        scenes: list[SceneId],
    ) -> _CloseVerdict:
        """Return whether this close may end ``frame_id``, and why not if it may not.

        Accepting is a value of its own, so no path can accept a close by falling
        off the end of a check. Locked.
        """
        held = self._judge_held(frame_id, scenes, (scene_id,))
        if isinstance(held, FrameEndRefused):
            return held
        if scene_id not in scenes:
            return FrameEndRefused(
                frame_id, f"scene {scene_id!r} is not in the frame", tuple(scenes)
            )
        on_live = self._judge_generation(frame_id, generation, scenes)
        if isinstance(on_live, FrameEndRefused):
            return on_live
        if not self._scenes.holds_roots(scene_id):
            return FrameEndRefused(
                frame_id, f"scene {scene_id!r} was cleared (stale close)", tuple(scenes)
            )
        return self._judge_endable(frame_id, scenes)

    def _judge_generation(
        self, frame_id: str, generation: FrameGeneration, scenes: list[SceneId]
    ) -> _CloseVerdict:
        """Return whether the press was made on the showing now live. Locked."""
        if generation == FrameGeneration.never_shown():
            return FrameEndRefused(
                frame_id, "close from a frame never drawn", tuple(scenes)
            )
        live = self._generations.generation_of(frame_id)
        if generation != live:
            return FrameEndRefused(
                frame_id,
                f"stale close: generation {generation.serial} of boot "
                f"{generation.boot!r} is not the live {live.serial} of {live.boot!r}",
                tuple(scenes),
            )
        return _CloseAccepted()
