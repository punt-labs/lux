"""FrameEndOutcome — what pressing a frame's close button came to, as a value."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

if TYPE_CHECKING:
    from punt_lux.wire.model.ids import SceneId

__all__ = ["FrameEndOutcome", "FrameEndRefused", "FrameEnded"]


@final
@dataclass(frozen=True, slots=True)
class FrameEnded:
    """The frame's content was removed; these scenes are to be redrawn empty."""

    scenes: frozenset[SceneId]


@final
@dataclass(frozen=True, slots=True)
class FrameEndRefused:
    """The Hub removed nothing.

    ``resend`` names the scenes whose Hub state the Display must redraw from, so
    the window the close button was drawn on matches what the Hub holds.
    """

    frame_id: str
    reason: str
    resend: tuple[SceneId, ...]

    def describe(self) -> str:
        """Return the refusal as a log line fragment naming the frame."""
        return f"frame {self.frame_id}: {self.reason}"


type FrameEndOutcome = FrameEnded | FrameEndRefused
