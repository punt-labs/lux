"""FrameEndOutcome — what pressing a frame's close button came to, as a value.

Each outcome knows how to carry itself out: what to mark for the Display to redraw,
what to log, and whether an owner is to be asked. The caller holds the outcome
and carries it out, so it never branches on which outcome it got.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, Protocol, final

if TYPE_CHECKING:
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.frame_generation import FrameGeneration
    from punt_lux.wire.model.ids import SceneId

logger = logging.getLogger(__name__)

__all__ = [
    "FrameEndOutcome",
    "FrameEndRefused",
    "FrameEndRelayed",
    "FrameEnded",
    "OwnerAsker",
    "SceneMarker",
]


class SceneMarker(Protocol):
    """Marks a scene for the Display to be sent again."""

    def mark_dirty(self, scene_id: SceneId) -> None:
        """Queue ``scene_id`` for a resend."""
        ...


class OwnerAsker(Protocol):
    """Asks a frame's owner to end it, over the owner's own listen leg."""

    def ask(self, request: FrameEndRelayed) -> object:
        """Send the end request without blocking the caller; say what became of it.

        The Display's close button ignores the answer: the relay has already
        logged a request it could not send. A door reports it to its caller.
        """
        ...


@final
@dataclass(frozen=True, slots=True)
class FrameEnded:
    """The frame's content was removed; these scenes are to be redrawn empty."""

    frame_id: str
    scenes: frozenset[SceneId]

    def carry_out(self, marks: SceneMarker, owner: OwnerAsker) -> None:
        """Mark every removed scene so the Display blanks its window."""
        _ = owner
        for scene_id in self.scenes:
            marks.mark_dirty(scene_id)
        logger.info("frame_end removed frame=%s", self.frame_id)


@final
@dataclass(frozen=True, slots=True)
class FrameEndRefused:
    """The Hub removed nothing.

    ``resend`` names the scenes whose Hub state the Display must redraw from, so
    the window the close button was drawn on matches what the Hub holds. ``cause``
    says whether the Hub holds no such frame or holds it and will not end it, so a
    door can report the first as unknown and the second as refused.
    """

    frame_id: str
    reason: str
    resend: tuple[SceneId, ...]
    cause: Literal["no_such_frame", "not_allowed"] = "not_allowed"

    def describe(self) -> str:
        """Return the refusal as a log line fragment naming the frame."""
        return f"frame {self.frame_id}: {self.reason}"

    def carry_out(self, marks: SceneMarker, owner: OwnerAsker) -> None:
        """Log the refusal and resend the scenes the Display must redraw from."""
        _ = owner
        logger.warning("frame_end dropped: %s", self.describe())
        for scene_id in self.resend:
            marks.mark_dirty(scene_id)


@final
@dataclass(frozen=True, slots=True)
class FrameEndRelayed:
    """The frame's owner holds a listen leg, so the owner is asked to end it.

    Nothing is removed: the owner ends what the content means and clears its own
    scenes. ``frame_id`` is the Hub's key, ``owner_frame`` the owner's own name.
    """

    frame_id: str
    owner: ConnectionId
    owner_frame: str
    generation: FrameGeneration

    def carry_out(self, marks: SceneMarker, owner: OwnerAsker) -> None:
        """Ask the owner; the Display is redrawn when the owner clears the scenes."""
        _ = marks
        owner.ask(self)


type FrameEndOutcome = FrameEnded | FrameEndRefused | FrameEndRelayed
