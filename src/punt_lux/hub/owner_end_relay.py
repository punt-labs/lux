"""OwnerEndRelay — ask a frame's owner to end it, and record what it answered.

The close button on an ``owner`` frame whose owner holds a listen leg becomes a
typed request on that leg (DES-107): service ``frame``, operation ``end``. The
owner ends what the content means and clears its scenes. A refusal, a fault, a
missed deadline or a lost leg leaves the content in place and is logged, so the
close button never silently lies. The wait runs on its own thread: the Display's
reader must not block for up to the call's deadline.
"""

from __future__ import annotations

import logging
import threading
from typing import TYPE_CHECKING, Protocol, Self, final

from punt_lux.hub.call_outcomes import (
    Lost,
    ProviderBusyError,
    Refused,
    Replied,
    TimedOut,
)

if TYPE_CHECKING:
    from punt_lux.hub.call_outcomes import CallOutcome
    from punt_lux.hub.client_calls import PendingCall
    from punt_lux.hub.frame_end_outcome import FrameEndRelayed
    from punt_lux.hub.owner_legs import OwnerLegs

logger = logging.getLogger(__name__)

__all__ = ["AnsweredEnds", "OwnerEndRelay"]


class AnsweredEnds(Protocol):
    """Told that an owner answered, or failed to answer, an end request."""

    def end_answered(self, frame_id: str) -> None:
        """Free ``frame_id`` to be asked again."""
        ...


def _describe(outcome: CallOutcome) -> str:
    """Say in words how a call that did not succeed ended."""
    match outcome:
        case Refused(code=code, reason=reason):
            return f"refused ({code}): {reason}"
        case TimedOut():
            return "no answer before the deadline"
        case Lost():
            return "the owner's leg ended first"
        case Replied():
            return "replied"


def _log_failure(request: FrameEndRelayed, why: str) -> None:
    """Record that the owner did not end the frame; its content stays."""
    logger.error("owner did not end frame %s: %s", request.frame_id, why)


@final
class OwnerEndRelay:
    """Send one end request to a frame's owner and settle what comes back."""

    _legs: OwnerLegs
    _frames: AnsweredEnds
    __slots__ = ("_frames", "_legs")

    def __new__(cls, legs: OwnerLegs, frames: AnsweredEnds) -> Self:
        self = super().__new__(cls)
        self._legs = legs
        self._frames = frames
        return self

    def ask(self, request: FrameEndRelayed) -> None:
        """Send ``request`` on the owner's leg and await the answer off-thread."""
        leg = self._legs.of(request.owner)
        if leg is None:
            _log_failure(request, "the owner has no listen leg")
            self._frames.end_answered(request.frame_id)
            return
        payload: dict[str, object] = {
            "frame_id": request.owner_frame,
            "generation": request.generation,
        }
        try:
            call = leg.relay("frame", "end", payload)
        except ProviderBusyError:
            _log_failure(request, "the owner is busy")
            self._frames.end_answered(request.frame_id)
            return
        threading.Thread(
            target=self._await, args=(request, call), name="owner-end", daemon=True
        ).start()

    def _await(self, request: FrameEndRelayed, call: PendingCall) -> None:
        """Wait for the owner's answer, log a failure, then free the frame."""
        outcome = call.wait()
        if not isinstance(outcome, Replied):
            _log_failure(request, _describe(outcome))
        self._frames.end_answered(request.frame_id)
