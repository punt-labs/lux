"""The success results a scene mutation returns."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

__all__ = ["Cleared", "SceneShown"]


class SceneShown(BaseModel):
    """Confirm that the Hub installed the scene and marked it for replication."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["ok"] = "ok"
    scene_id: str
    # The frame's generation, increasing per frame id each time it is first shown;
    # 0 never names one.
    frame_generation: int = 0


class Cleared(BaseModel):
    """The caller's scenes — all, or the one named — were removed and blanked."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["ok"] = "ok"
