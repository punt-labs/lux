"""The wire values of an owner's end notice: what is owed, and its acknowledgement."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

from punt_lux.wire.model.frame_generation import FrameGeneration

__all__ = ["AckEndFrame", "OwedEnd"]


class OwedEnd(BaseModel):
    """An end the Hub owes an owner: the frame the user closed, and which one.

    ``frame_id`` is the owner's own name for the frame. ``generation`` tells a
    replayed notice for an ended frame from the frame that replaced it under the
    same name.
    """

    model_config = ConfigDict(frozen=True)

    frame_id: str
    generation: FrameGeneration


class AckEndFrame(BaseModel):
    """The owner's acknowledgement that its end handler ran for this notice."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["end_ack"] = "end_ack"
    frame_id: str
    generation: FrameGeneration
