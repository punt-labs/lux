"""FrameHandler -- decides what a decoded frame from one client means."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    import socket

    from punt_lux.display.connection.arrivals import Arrival
    from punt_lux.display.connection.client_generation import ClientGeneration
    from punt_lux.wire.model import Message
    from punt_lux.wire.model.hub_id import HubId

__all__ = ["FrameDecision", "FrameHandler"]


@dataclass(frozen=True, slots=True)
class FrameDecision:
    """What the connection loop does with one decoded frame.

    ``ends`` are other clients the loop ends first, before anything else here
    (a stale Hub a new one preempts). ``replies`` go back to the sender at once,
    in order. ``arrivals`` go to the render thread, in order. ``keep_open`` is
    false when the peer must be dropped (a refusal the protocol ends the
    connection on). ``terminal_of`` names the Hub whose terminal bytes the
    sender's socket carries from now on: the loop stops reading it as a client.
    """

    ends: tuple[ClientGeneration, ...] = ()
    replies: tuple[Message, ...] = ()
    arrivals: tuple[Arrival, ...] = ()
    keep_open: bool = True
    terminal_of: tuple[HubId, ...] = ()


class FrameHandler(Protocol):
    """The identity and acceptance rules the connection loop consults.

    Every method runs on the connection thread and may touch only state that
    thread owns. A handler never imports the replica or a renderer.
    """

    def admitted(self, generation: ClientGeneration, sock: socket.socket) -> None:
        """Record a freshly accepted client and the socket it connected on."""
        ...

    def handle(self, generation: ClientGeneration, message: Message) -> FrameDecision:
        """Decide the reply and the render-side arrivals for ``message``."""
        ...

    def departed(self, generation: ClientGeneration) -> tuple[Arrival, ...]:
        """Forget ``generation`` and return the arrivals its departure causes."""
        ...

    def is_hub(self, generation: ClientGeneration) -> bool:
        """Whether ``generation`` has identified as a Hub."""
        ...

    def generation_for_hub(self, hub_token: str) -> ClientGeneration | None:
        """Return the live client declaring ``hub_token``.

        ``None`` is the documented answer when no live client declares it (the
        Hub is absent or mid-reconnect), not an error.
        """
        ...
