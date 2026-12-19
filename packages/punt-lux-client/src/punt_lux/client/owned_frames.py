"""OwnedFrames — the frames an owner holds, each at the generation the Hub numbered.

The owner never numbers a showing. It learns a frame's generation from the reply to
its show, or adopts the live one the Hub reports in the handshake after an absence.
The generation tells an owed end for a showing the owner already replaced from one
for the showing it holds.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from collections.abc import Iterable

    from punt_lux.wire.model.frame_generation import FrameGeneration
    from punt_lux.wire.model.messages.kept_frame import KeptFrame

__all__ = ["OwnedFrames"]


@final
class OwnedFrames:
    """``frame id → generation`` for each frame this owner holds."""

    _held: dict[str, FrameGeneration]
    __slots__ = ("_held",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._held = {}
        return self

    def remember(self, frame_id: str, generation: FrameGeneration) -> None:
        """Hold ``generation`` for ``frame_id`` unless a later one of its boot is held.

        A generation from another Hub boot replaces the one held: the Hub restarted,
        and what the owner held belongs to a frame the Hub no longer has.
        """
        kept = self._held.get(frame_id)
        if kept is None or not kept.supersedes(generation):
            self._held[frame_id] = generation

    def adopt(self, kept: Iterable[KeptFrame]) -> None:
        """Hold each frame the Hub kept at its live generation.

        What the owner already holds stays: an older generation of the same boot
        only ever makes it skip a stale end, which is correct whatever the Hub kept.
        """
        for frame in kept:
            self.remember(frame.frame_id, frame.generation)

    def holds(self, frame_id: str) -> bool:
        """Return whether this owner holds a showing of ``frame_id``."""
        return frame_id in self._held

    def replaced(self, frame_id: str, generation: FrameGeneration) -> bool:
        """Return whether the owner holds a later showing of ``frame_id``'s boot."""
        held = self._held.get(frame_id)
        return held is not None and held.supersedes(generation)
