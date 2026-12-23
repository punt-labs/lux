"""Owner-local scene changes on the negotiated scenes listener."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

__all__ = ["SceneNotice", "SceneRemoved"]


class SceneNotice(BaseModel):
    """A scene was shown. An empty title uses the local ID."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["scene"] = "scene"
    scene_id: str
    title: str


class SceneRemoved(BaseModel):
    """The owner's scene has no remaining roots."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["scene_removed"] = "scene_removed"
    scene_id: str
