"""DisplayLinkOperations — report the Hub's observed display-link state.

Pure classification: no round-trip to the display, only local facts (the
connection's live/dead state, the replicator's pending retry delay, the
store's live-scene count) so a caller learns the state even while the
display is unreachable (design §6).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, Protocol, Self, final, runtime_checkable

from punt_lux.hub.display_linkage import DisplayLinkage
from punt_lux.operations.ports import DirtyMarker
from punt_lux.wire.model.identity import HubId
from punt_lux.wire.operations.display_link import (
    ConnectedLinkState,
    DisconnectedLinkState,
    DisplayLinkState,
)

if TYPE_CHECKING:
    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.operations.display_port import DisplayPort

__all__ = ["DisplayLinkOperations", "ReplicatorLink"]

# Each dict's declared value type is the exact Literal its shape needs, so a
# lookup narrows for free -- no cast, no runtime branch on the tag string.
_CONNECTED_TAG: dict[DisplayLinkage, Literal["connected_active", "connected_idle"]] = {
    DisplayLinkage.CONNECTED_ACTIVE: "connected_active",
    DisplayLinkage.CONNECTED_IDLE: "connected_idle",
}
_DISCONNECTED_TAG: dict[DisplayLinkage, Literal["held", "disconnected"]] = {
    DisplayLinkage.HELD: "held",
    DisplayLinkage.DISCONNECTED: "disconnected",
}


@runtime_checkable
class ReplicatorLink(DirtyMarker, Protocol):
    """``DirtyMarker`` plus the pending not-connected retry delay, in seconds."""

    @property
    def disconnected_delay(self) -> float: ...


@final
class DisplayLinkOperations:
    """Classify the Hub's display link from local state only — no round-trip."""

    _display_port: DisplayPort
    _display: HubDisplay
    _replicator: ReplicatorLink
    __slots__ = ("_display", "_display_port", "_replicator")

    def __new__(
        cls,
        display_port: DisplayPort,
        display: HubDisplay,
        replicator: ReplicatorLink,
    ) -> Self:
        self = super().__new__(cls)
        self._display_port = display_port
        self._display = display
        self._replicator = replicator
        return self

    def get_link(self) -> DisplayLinkState:
        """Return the connected/disconnected link state; this never faults.

        ``hub_host``/``hub_pid`` name which Hub, on which machine, holds this
        state (design §9) -- an agent seeing ``HELD`` needs to know where to
        look, not just that content is waiting somewhere.
        """
        count = len(self._display.live_scene_ids())
        # The name the Display checks this Hub's certificate against.
        hub = HubId.current()
        host, pid = hub.hostname, hub.pid
        linkage = DisplayLinkage.classify(
            connected=self._display_port.is_connected, live_scene_count=count
        )
        if linkage in _CONNECTED_TAG:
            return ConnectedLinkState(
                linkage=_CONNECTED_TAG[linkage],
                live_scene_count=count,
                hub_host=host,
                hub_pid=pid,
            )
        return DisconnectedLinkState(
            linkage=_DISCONNECTED_TAG[linkage],
            live_scene_count=count,
            retry_delay_seconds=self._replicator.disconnected_delay,
            hub_host=host,
            hub_pid=pid,
        )
