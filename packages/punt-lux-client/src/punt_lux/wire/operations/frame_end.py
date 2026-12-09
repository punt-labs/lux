"""What ending a frame came to: its content removed, or its owner asked to end it."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

__all__ = ["FrameEndOutcome", "FrameEndResult"]

type FrameEndOutcome = Literal["removed", "owner_asked"]


class FrameEndResult(BaseModel):
    """The frame's declared end action ran.

    ``removed`` means the Hub removed the frame's content (``hub_remove``).
    ``owner_asked`` means the frame's owner holds a listen leg and was sent the
    end request (``owner``); the content stays until the owner clears its scenes.
    ``frame_id`` is the Hub's id for the frame, whichever name the caller gave.
    """

    model_config = ConfigDict(frozen=True)

    kind: Literal["ok"] = "ok"
    frame_id: str
    outcome: FrameEndOutcome

    def to_dict(self) -> dict[str, object]:
        """Return the result as the JSON object every surface renders."""
        return {"kind": self.kind, "frame_id": self.frame_id, "outcome": self.outcome}
