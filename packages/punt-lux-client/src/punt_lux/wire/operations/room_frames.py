"""Read-only local Room results. No Display state or write credentials."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

from punt_lux.wire.model.frame_provenance import FrameProvenance
from punt_lux.wire.operations.query_inspection import InspectedElement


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


class RoomFrames(BaseModel):
    """Frames the caller may read on this Hub."""

    model_config = ConfigDict(frozen=True)
    coverage: Literal["local"] = "local"
    frames: list[RoomFrame]


class FrameInspection(RoomFrame):
    """An output and its readable contents on this Hub."""

    coverage: Literal["local"] = "local"
    scenes: list[RoomScene]
