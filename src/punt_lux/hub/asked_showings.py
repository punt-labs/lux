"""AskedShowings — which showing of each frame its owner was asked to end (DES-109)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from punt_lux.wire.model.frame_generation import FrameGeneration

__all__ = ["AskedShowings"]


@final
class AskedShowings:
    """The showing of each frame whose owner has an end request outstanding.

    Owners reuse frame ids, so a mark names the showing it was set for: an answer
    for an older showing never frees a newer one, and a request for a newer showing
    replaces a mark an older one left. Holds no lock; the caller serialises access.
    """

    _marks: dict[str, FrameGeneration]
    __slots__ = ("_marks",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._marks = {}
        return self

    def ask(self, frame_id: str, generation: FrameGeneration) -> bool:
        """Mark ``generation`` of ``frame_id`` asked; say whether it was new."""
        if self._marks.get(frame_id) == generation:
            return False
        self._marks[frame_id] = generation
        return True

    def answered(self, frame_id: str, generation: FrameGeneration) -> None:
        """Clear the mark of ``frame_id`` only when it was set for ``generation``."""
        if self._marks.get(frame_id) == generation:
            del self._marks[frame_id]

    def forget(self, frame_id: str) -> None:
        """Clear ``frame_id``'s mark whatever showing it names: the frame is gone."""
        self._marks.pop(frame_id, None)
