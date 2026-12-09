"""End a frame as a caller of a door asks, running the frame's declared end action."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.frame_end_outcome import FrameEnded, FrameEndRefused
from punt_lux.hub.owner_end_relay import OwnerEndRelay
from punt_lux.hub.owner_legs import OwnerLegs
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.frame_end import FrameEndResult

if TYPE_CHECKING:
    from punt_lux.hub.frame_end_outcome import FrameEndOutcome
    from punt_lux.hub.frame_lifecycle import FrameLifecycle
    from punt_lux.hub.hub_clients import HubClientRegistry
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.operations.ports import DirtyMarker

__all__ = ["FrameEnder"]


@final
class FrameEnder:
    """Resolve the frame a door names and end its current showing, or refuse.

    The Display's close button and a door reach the same ``FrameLifecycle`` and
    carry out the same outcomes: the scenes of a removed frame are redrawn blank
    and an owner holding a listen leg is asked over it. The caller of a door has
    no generation to name, so the Hub ends whatever showing is live.
    """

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

    def end(self, frame: str, caller: ConnectionId) -> FrameEndResult | OpError:
        """End ``frame``, which names one of ``caller``'s own frames or a Hub frame id.

        A name ``caller`` gave one of its own frames resolves to that frame; any
        other string is taken as the Hub's id for a frame, as the frame listing
        shows it. A string that names neither is ``not_found``. A frame whose end
        action is ``none``, or whose owner was already asked, is ``rejected``.
        """
        outcome = self._frames.end_current(self._resolve(frame, caller))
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
    def _report(outcome: FrameEndOutcome) -> FrameEndResult | OpError:
        """Say what ending the frame came to, in the doors' one vocabulary."""
        if isinstance(outcome, FrameEndRefused):
            if outcome.cause == "no_such_frame":
                return OpError(code="not_found", reason=outcome.describe())
            return OpError(code="rejected", reason=outcome.describe())
        if isinstance(outcome, FrameEnded):
            return FrameEndResult(frame_id=outcome.frame_id, outcome="removed")
        return FrameEndResult(frame_id=outcome.frame_id, outcome="owner_asked")
