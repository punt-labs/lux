"""What ending a frame came to: its content removed, or its owner asked to end it."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

__all__ = ["FrameEndOutcome", "FrameEndResult"]

type FrameEndOutcome = Literal["removed", "owner_asked"]


class FrameEndResult(BaseModel):
    """The frame's declared end action ran.

    ``removed`` means the Hub removed the frame's content (``hub_remove``).
    ``owner_asked`` means the end request was handed to the frame's owner over
    its listen leg (``owner``); the content stays until the owner clears its
    scenes. If the owner's connection drops while the request is still pending,
    the Hub removes the content and records an owed end for the owner, but only
    if that showing is still current. The owed end is in-memory Hub state
    delivered on the owner's next reconnect, not a durable retry; a Hub restart
    loses it.
    ``frame_id`` is the Hub's id for the frame, whichever name the caller gave.
    """

    model_config = ConfigDict(frozen=True)

    kind: Literal["ok"] = "ok"
    frame_id: str
    outcome: FrameEndOutcome

    def to_dict(self) -> dict[str, object]:
        """Return the result as the JSON object every surface renders."""
        return {"kind": self.kind, "frame_id": self.frame_id, "outcome": self.outcome}
