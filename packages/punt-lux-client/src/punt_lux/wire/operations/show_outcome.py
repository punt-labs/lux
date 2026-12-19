"""What became of a show an owner stopped waiting for."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.messages.kept_frame import KeptFrame

__all__ = ["ShowOutcome", "ShowOutcomeKind"]

type ShowOutcomeKind = Literal["applied", "dropped", "unknown"]


class ShowOutcome(BaseModel):
    """The Hub's final answer about one show request.

    ``applied`` names the generation the show installed. ``dropped`` means the Hub
    never applied it and never will. ``unknown`` means the Hub holds no record: it
    carries the frames it keeps for the owner, so the owner can reconcile; the Hub
    refuses the request if it arrives later.
    """

    model_config = ConfigDict(frozen=True)

    kind: Literal["ok"] = "ok"
    outcome: ShowOutcomeKind
    frame_generation: FrameGeneration = FrameGeneration.never_shown()
    kept_frames: tuple[KeptFrame, ...] = ()
