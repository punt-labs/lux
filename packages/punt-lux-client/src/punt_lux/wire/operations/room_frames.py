"""Read-only Room results. No Display state or write credentials."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from punt_lux.wire.model.frame_provenance import FrameProvenance
from punt_lux.wire.operations.display_frames import FrameState, FrameStates
from punt_lux.wire.operations.query_inspection import InspectedElement

type Coverage = Literal["local", "complete", "partial"]


class RoomScene(BaseModel):
    """Public element tree of one scene, in presentation order."""

    model_config = ConfigDict(frozen=True)
    scene_id: str
    elements: list[InspectedElement]


class RoomFrame(BaseModel):
    """One placed output, even when minimized."""

    model_config = ConfigDict(frozen=True)
    frame_id: str
    title: str
    minimized: bool
    provenance: FrameProvenance
    scene_ids: tuple[str, ...] = Field(default=(), exclude=True)

    def inspected(self, scenes: list[RoomScene]) -> FrameInspection:
        """Combine public summary facts and the matching ordered content."""
        return FrameInspection(
            frame_id=self.frame_id,
            title=self.title,
            minimized=self.minimized,
            provenance=self.provenance,
            scenes=scenes,
        )

    def display_state(self) -> FrameState:
        """Represent this local frame in the display listing vocabulary."""
        return FrameState(
            frame_id=self.frame_id,
            title=self.title,
            visibility="docked" if self.minimized else "on_screen",
            scene_ids=list(self.scene_ids),
        )


class RoomFrames(BaseModel):
    """Frames the caller may read on this Hub."""

    model_config = ConfigDict(frozen=True)
    coverage: Coverage = "local"
    frames: list[RoomFrame]

    def display_states(self) -> FrameStates:
        """Keep the display route's response shape without disclosing other Rooms."""
        return FrameStates(frames=[frame.display_state() for frame in self.frames])


class FrameInspection(BaseModel):
    """An output and its readable contents on this Hub."""

    model_config = ConfigDict(frozen=True)
    frame_id: str
    title: str
    minimized: bool
    provenance: FrameProvenance
    coverage: Coverage = "local"
    scenes: list[RoomScene]
