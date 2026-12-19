"""The wire value of a frame the Hub kept for an owner across its absence."""

from __future__ import annotations

from typing import Self

from pydantic import BaseModel, ConfigDict

from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.frame_generation import FrameGeneration

__all__ = ["KeptFrame"]


class KeptFrame(BaseModel):
    """A frame the Hub still holds for an owner: its name, live showing and scenes.

    The ids are the owner's own names, not the store's composed keys, so the owner
    recognizes what it showed. ``generation`` is the Hub's number for the live
    showing: the owner adopts it and never numbers a showing itself.
    """

    model_config = ConfigDict(frozen=True)

    frame_id: str
    generation: FrameGeneration
    scene_ids: tuple[str, ...]

    @classmethod
    def from_composed(
        cls, frame_id: str, generation: FrameGeneration, scene_ids: tuple[str, ...]
    ) -> Self:
        """Build the owner's view of a frame from the store's composed keys."""
        return cls(
            frame_id=ConnectionScopedId.from_composed(frame_id).local_id,
            generation=generation,
            scene_ids=tuple(
                ConnectionScopedId.from_composed(scene).local_id for scene in scene_ids
            ),
        )
