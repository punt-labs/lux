"""The success results a scene mutation returns."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from punt_lux.wire.model.frame_generation import FrameGeneration

__all__ = ["Cleared", "SceneShown"]


class SceneShown(BaseModel):
    """Confirm that the Hub installed the scene and marked it for replication."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["ok"] = "ok"
    scene_id: str
    # The frame's generation, counted per frame id each time it is first shown;
    # absent when the operation shows no frame (an update).
    frame_generation: FrameGeneration | None = None
    # Returned only to the authenticated launch. The SDK removes this private
    # capability before handing the result to the app.
    patch_key: str = Field(default="", repr=False, exclude_if=lambda key: not key)


class Cleared(BaseModel):
    """The caller's scenes — all, or the one named — were removed and blanked."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["ok"] = "ok"
