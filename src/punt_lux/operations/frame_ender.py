"""End a frame as a caller of a door asks, running the frame's declared end action."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.hub.frame_end_outcome import FrameEndRefused, FrameEndRelayed
from punt_lux.hub.owner_end_relay import OwnerEndRelay
from punt_lux.hub.owner_legs import OwnerLegs
from punt_lux.hub.window_rights import WindowRights
from punt_lux.wire.model.owner_counts import ShowRequestId
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.frame_end import FrameEndResult

if TYPE_CHECKING:
    from punt_lux.hub.frame_end_outcome import FrameEnded, FrameEndOutcome
    from punt_lux.hub.frame_lifecycle import FrameLifecycle
    from punt_lux.hub.hub_clients import HubClientRegistry
    from punt_lux.hub.owner_end_relay import EndDelivery
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.operations.ports import DirtyMarker
    from punt_lux.operations.room_requests import RoomAccess
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.operations.common import OpErrorCode
    from punt_lux.wire.operations.frame_end import FrameEndOutcome as ReportedOutcome

__all__ = ["FrameEnder"]


@final
class FrameEnder:
    """Resolve the frame a door names and end its current showing, or refuse.

    The Display's close button and a door reach the same ``FrameLifecycle`` and
    carry out the same outcomes: the scenes of a removed frame are redrawn blank
    and an owner holding a listen leg is asked over it. The caller of a door has
    no generation to name, so the Hub ends whatever showing is live.
    """

    # What a door reports for an end request that reached the owner, or found it gone.
    _REPORTED: ClassVar[dict[str, ReportedOutcome]] = {
        "sent": "owner_asked",
        "owner_gone": "removed",
    }
    # How a door refuses an end request that did not reach the owner: code, why,
    # and whether calling again can succeed.
    _REFUSED: ClassVar[dict[str, tuple[OpErrorCode, str, bool]]] = {
        "busy": ("provider_unavailable", "its owner is busy; try again", True),
        "failed": ("fault", "the end request could not be sent", False),
        "replaced": (
            "rejected",
            "it was shown again before it could be ended; the new showing stays",
            False,
        ),
    }
    _frames: FrameLifecycle
    _marks: DirtyMarker
    _owner: OwnerEndRelay
    __slots__ = ("_frames", "_marks", "_owner")

    def __new__(
        cls, frames: FrameLifecycle, marks: DirtyMarker, clients: HubClientRegistry
    ) -> Self:
        self = super().__new__(cls)
        self._frames = frames
        self._marks = marks
        self._owner = OwnerEndRelay(OwnerLegs(clients), frames, marks)
        return self

    def show_outcome(
        self, nonce: str, number: int, caller: ConnectionId
    ) -> dict[str, object]:
        """Return the outcome of ``caller``'s show (``nonce``, ``number``) as JSON.

        Asking settles the request. The record is kept per connection identity, so
        an id the caller never sent reads ``unknown``, never another caller's.
        """
        request = ShowRequestId(nonce=nonce, number=number)
        return self._frames.show_outcome(caller, request).model_dump(mode="json")

    def end_for(
        self, frame: str, scope: Scope, rooms: RoomAccess | None
    ) -> FrameEndResult | OpError:
        """Check ownership or current Room access under the same lock as the end."""
        if rooms is None or not frame.strip():
            return self.end(frame, scope.connection_id)
        with rooms.store.write_lock():
            target = self._resolve(frame, scope.connection_id)
            rights = WindowRights(rooms.store, scope)
            if (
                scope.files_session
                or not rights.matches_end(target)
                or not rights.frame(target)
            ):
                return OpError(code="not_found", reason="no such frame")
            if not rights.owns(target) and not rooms.contains(scope, target):
                return OpError(code="not_found", reason="no such frame")
            outcome = self._frames.end_current(target)
        return self._finish(outcome)

    def end(self, frame: str, caller: ConnectionId) -> FrameEndResult | OpError:
        """End ``frame``, which names one of ``caller``'s own frames or a Hub frame id.

        A name ``caller`` gave one of its own frames resolves to that frame; any
        other string is taken as the Hub's id for a frame, as the frame listing
        shows it. A blank name is ``invalid_request`` and a string that names
        neither is ``not_found``. A frame whose end action is ``none``, or whose
        owner was already asked, is ``rejected``. An owner frame is reported by
        what became of the request: ``owner_asked`` only when it was sent,
        ``removed`` when the owner had left, and an error when it could not be
        sent.
        """
        if not frame.strip():
            return OpError(code="invalid_request", reason="frame id must not be blank")
        return self._finish(self._frames.end_current(self._resolve(frame, caller)))

    def _finish(self, outcome: FrameEndOutcome) -> FrameEndResult | OpError:
        if isinstance(outcome, FrameEndRelayed):
            return self._delivered(outcome, self._owner.ask(outcome))
        outcome.carry_out(self._marks, self._owner)
        return self._report(outcome)

    def _resolve(self, frame: str, caller: ConnectionId) -> str:
        """Return the Hub's id for ``frame``: the caller's own name, else as given."""
        try:
            own = self._frames.frame_id_for_local(frame, connection=caller)
        except ValueError:
            # A Hub id carries the unit separator a local name may not, so a name
            # that cannot compose is a Hub id.
            own = None
        return frame if own is None else own

    @staticmethod
    def _report(outcome: FrameEnded | FrameEndRefused) -> FrameEndResult | OpError:
        """Say what ending the frame came to, in the doors' one vocabulary."""
        if isinstance(outcome, FrameEndRefused):
            if outcome.cause == "no_such_frame":
                return OpError(code="not_found", reason=outcome.describe())
            return OpError(code="rejected", reason=outcome.describe())
        return FrameEndResult(frame_id=outcome.frame_id, outcome="removed")

    @classmethod
    def _delivered(
        cls, outcome: FrameEndRelayed, delivery: EndDelivery
    ) -> FrameEndResult | OpError:
        """Say what became of the end request sent to the frame's owner."""
        frame_id = outcome.frame_id
        refused = cls._REFUSED.get(delivery)
        if refused is not None:
            code, why, retryable = refused
            reason = f"frame {frame_id}: {why}"
            return OpError(code=code, reason=reason, retryable=retryable)
        return FrameEndResult(frame_id=frame_id, outcome=cls._REPORTED[delivery])
