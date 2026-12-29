"""FrameIntake -- takes in what the connection thread handed over, per frame."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.connection.arrivals import ClientIdentified
from punt_lux.display.connection.link_arrivals import HubTerminalArrival

if TYPE_CHECKING:
    from punt_lux.display.arrival_applier import ArrivalApplier
    from punt_lux.display.connection.arrivals import Arrival
    from punt_lux.display.handoff import Handoff
    from punt_lux.display.terminal.remote_pools import RemotePools
    from punt_lux.display.window_lifecycle import WindowLifecycle

__all__ = ["FrameIntake"]


@final
class FrameIntake:
    """Drains the handoff's inbox, once at the top of each frame.

    Terminal link arrivals go to the pool of the Hub that owns that link; every
    other arrival goes to the applier. The terminals also learn which instance
    each identified Hub is.

    It also forwards the window's opening and closing to the process lifecycle.
    The first frame it begins is the first the window paints: that tells the
    process the window is up, so its startup deadline stands down.
    """

    _handoff: Handoff
    _arrivals: ArrivalApplier
    _terminals: RemotePools
    _lifecycle: WindowLifecycle
    _is_first_frame: bool
    __slots__ = (
        "_arrivals",
        "_handoff",
        "_is_first_frame",
        "_lifecycle",
        "_terminals",
    )

    def __new__(
        cls,
        *,
        handoff: Handoff,
        arrivals: ArrivalApplier,
        terminals: RemotePools,
        lifecycle: WindowLifecycle,
    ) -> Self:
        self = super().__new__(cls)
        self._handoff = handoff
        self._arrivals = arrivals
        self._terminals = terminals
        self._lifecycle = lifecycle
        self._is_first_frame = True
        return self

    @property
    def handoff(self) -> Handoff:
        """Return the render thread's end of the connection thread's queues."""
        return self._handoff

    def window_opened(self) -> None:
        """Tell the process its window exists."""
        self._lifecycle.window_opened()

    def window_closing(self) -> None:
        """Tell the process its window is going away."""
        self._lifecycle.window_closing()

    def apply(self, arrival: Arrival) -> None:
        """Apply one arrival the connection thread handed over."""
        if isinstance(arrival, HubTerminalArrival):
            self._terminals.apply(arrival)
            return
        if isinstance(arrival, ClientIdentified):
            self._terminals.identified(arrival.hub, arrival.hub_instance_id)
        self._arrivals.apply(arrival)

    def begin_frame(self) -> None:
        """Apply everything the connection thread posted since the last frame."""
        if self._is_first_frame:
            self._is_first_frame = False
            self._lifecycle.first_frame()
        for arrival in self._handoff.drain():
            self.apply(arrival)
