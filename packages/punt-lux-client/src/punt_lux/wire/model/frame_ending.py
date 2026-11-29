"""FrameEnding — what a frame's owner declares about its lifetime and its close button.

The owner of a frame declares two things per frame when it shows into it: how
long the content lives (``detached`` outlives its owner, ``owned`` is cleaned
up after its owner leaves) and what the close button does (``hub_remove``
lets the Hub take the content down, ``owner`` asks the owner to end it,
``none`` offers no close button).
Asking the owner only makes sense for content tied to that owner, so
``owner`` requires ``owned``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, final

__all__ = [
    "DEFAULT_ENDING",
    "EndAction",
    "EndingPairingError",
    "FrameEnding",
    "FrameLifetime",
]

type FrameLifetime = Literal["detached", "owned"]
type EndAction = Literal["hub_remove", "owner", "none"]


@final
class EndingPairingError(ValueError):
    """Raised when ``owner`` is declared without ``owned``."""

    @property
    def reason(self) -> str:
        """Why the declaration was refused, in the caller's field names."""
        return str(self)


@final
@dataclass(frozen=True, slots=True)
class FrameEnding:
    """A frame's declared lifetime and the action its close button runs."""

    lifetime: FrameLifetime = "detached"
    end_action: EndAction = "hub_remove"

    def __post_init__(self) -> None:
        if self.end_action == "owner" and self.lifetime != "owned":
            raise EndingPairingError(
                "frame_end_action 'owner' requires frame_lifetime 'owned', "
                f"got frame_lifetime={self.lifetime!r}"
            )

    @property
    def endable(self) -> bool:
        """Return whether the Display offers a close button for this frame."""
        return self.end_action != "none"

    def declaration(self) -> str:
        """Return both values in the caller's field names."""
        return f"frame_lifetime={self.lifetime!r}, frame_end_action={self.end_action!r}"

    def differences_from(self, held: FrameEnding) -> str:
        """Return the values here that differ from ``held``, in the caller's names."""
        parts = [
            f"{name}={offered!r}"
            for name, offered, kept in (
                ("frame_lifetime", self.lifetime, held.lifetime),
                ("frame_end_action", self.end_action, held.end_action),
            )
            if offered != kept
        ]
        return ", ".join(parts)


# The declaration a frame carries when its owner states none.
DEFAULT_ENDING = FrameEnding()
