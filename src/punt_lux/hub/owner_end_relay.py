"""OwnerEndRelay — ask a frame's owner to end it, and record what it answered.

The close button on an ``owner`` frame whose owner holds a listen leg becomes a
typed request on that leg (DES-107): service ``frame``, operation ``end``. The
owner ends what the content means and clears its scenes. A refusal, a fault, a
missed deadline or a request that could not be sent leaves the content in place
and is logged, so the close button never silently lies. An owner whose leg ended
before it answered is gone: the content is removed and the end kept owed, as for
an owner that was never connected. The wait runs on its own thread: the Display's
reader must not block for up to the call's deadline.
"""

from __future__ import annotations

import logging
import threading
from typing import TYPE_CHECKING, Literal, Protocol, Self, final

from punt_lux.hub.call_outcomes import (
    Lost,
    ProviderBusyError,
    Refused,
    Replied,
    TimedOut,
)
from punt_lux.kernel.programmer_error import ProgrammerError

if TYPE_CHECKING:
    from punt_lux.hub.client_calls import PendingCall
    from punt_lux.hub.frame_end_outcome import FrameEndRelayed, SceneMarker
    from punt_lux.hub.owner_legs import OwnerLegs, RelayLeg
    from punt_lux.wire.model.ids import SceneId

logger = logging.getLogger(__name__)

__all__ = ["EndAnswers", "OwnerEndRelay"]

# What became of an end request a caller asked the relay to send.
type EndDelivery = Literal["sent", "owner_gone", "replaced", "busy", "failed"]


class EndAnswers(Protocol):
    """What the frame store does when an owner answers, or fails to answer."""

    def end_answered(self, request: FrameEndRelayed) -> None:
        """Free the showing ``request`` asked about to be asked again."""
        ...

    def owner_lost(self, request: FrameEndRelayed) -> frozenset[SceneId]:
        """Remove the frame of an owner that left, owe it the end, return the scenes."""
        ...


def _describe(outcome: Refused | TimedOut) -> str:
    """Say in words how a call that did not succeed ended."""
    if isinstance(outcome, Refused):
        return f"refused ({outcome.code}): {outcome.reason}"
    return "no answer before the deadline"


@final
class OwnerEndRelay:
    """Send one end request to a frame's owner and settle what comes back."""

    _legs: OwnerLegs
    _frames: EndAnswers
    _marks: SceneMarker
    __slots__ = ("_frames", "_legs", "_marks")

    def __new__(cls, legs: OwnerLegs, frames: EndAnswers, marks: SceneMarker) -> Self:
        self = super().__new__(cls)
        self._legs = legs
        self._frames = frames
        self._marks = marks
        return self

    def ask(self, request: FrameEndRelayed) -> EndDelivery:
        """Send ``request`` on the owner's leg and await the answer off-thread.

        Returns:
            ``sent`` when the request is on the owner's leg, ``owner_gone`` when
            the owner had no leg and its content was removed, ``replaced`` when
            the owner had no leg and the frame had been shown again (nothing is
            removed), ``busy`` when the owner already holds its limit of pending
            calls, and ``failed`` when the request could not be written or its
            wait could not be started. Only ``sent`` leaves the frame waiting on
            the owner; every other answer, and every exception, frees it to be
            asked again.

        When the wait thread cannot start, the request may already be on the
        owner's leg, so a later close can send it again; end handlers are required
        to be idempotent. The call is abandoned, which frees its slot on the
        session, and a late reply from the owner is dropped as unknown.
        """
        delivery: EndDelivery = "failed"
        try:
            delivery = self._deliver(request)
        except ProgrammerError:
            raise
        except Exception:
            logger.exception("owner end request for frame %s failed", request.frame_id)
        finally:
            # ``owner_gone`` and ``replaced`` were already released by owner_lost.
            if delivery not in ("sent", "owner_gone", "replaced"):
                self._frames.end_answered(request)
        return delivery

    def _deliver(self, request: FrameEndRelayed) -> EndDelivery:
        """Put the request on the owner's leg and start the wait for its answer."""
        leg = self._legs.of(request.owner)
        if leg is None:
            return "owner_gone" if self._owner_left(request) else "replaced"
        call = self._send(leg, request)
        if isinstance(call, str):
            return call
        try:
            threading.Thread(
                target=self._await, args=(request, call), name="owner-end", daemon=True
            ).start()
        except BaseException:
            call.abandon()
            raise
        return "sent"

    @staticmethod
    def _send(
        leg: RelayLeg, request: FrameEndRelayed
    ) -> PendingCall | Literal["busy", "failed"]:
        """Put the request on the leg; say why when it could not be sent."""
        try:
            return leg.relay(
                "frame",
                "end",
                {
                    "frame_id": request.owner_frame,
                    "generation": request.generation.model_dump(),
                },
            )
        except ProviderBusyError:
            logger.error(
                "owner did not end frame %s: the owner is busy", request.frame_id
            )
            return "busy"
        except ProgrammerError:
            raise
        except Exception:
            logger.exception("owner end request for frame %s failed", request.frame_id)
            return "failed"

    def _await(self, request: FrameEndRelayed, call: PendingCall) -> None:
        """Wait for the owner's answer and act on it; always free the frame."""
        try:
            outcome = call.wait()
            if isinstance(outcome, Lost):
                self._owner_left(request)
            elif isinstance(outcome, Replied):
                logger.info("owner ended frame %s", request.frame_id)
            else:
                logger.error(
                    "owner did not end frame %s: %s",
                    request.frame_id,
                    _describe(outcome),
                )
        except ProgrammerError:
            raise
        except Exception:
            logger.exception("owner end for frame %s failed", request.frame_id)
        finally:
            self._frames.end_answered(request)

    def _owner_left(self, request: FrameEndRelayed) -> bool:
        """Remove the frame of an owner that is gone; say whether anything was removed.

        Nothing is removed when the frame was shown again since the request.
        """
        removed = self._frames.owner_lost(request)
        if not removed:
            logger.warning(
                "owner of frame %s left; the frame was shown again, nothing removed",
                request.frame_id,
            )
            return False
        logger.warning(
            "owner of frame %s left before ending it; content removed, end owed",
            request.frame_id,
        )
        for scene_id in removed:
            self._marks.mark_dirty(scene_id)
        return True
