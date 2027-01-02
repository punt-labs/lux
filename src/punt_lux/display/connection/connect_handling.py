"""ConnectHandling -- what a Connect message does: gates, preemption, identity."""

from __future__ import annotations

import logging
import socket
import ssl
import time
from typing import TYPE_CHECKING, Literal, Self, final

from punt_lux.display.connection.arrivals import ClientDeparted, ClientIdentified
from punt_lux.display.connection.frame_handler import FrameDecision
from punt_lux.display.connection.peer_identity import PeerIdentity
from punt_lux.kernel.socket_owner import SocketOwner
from punt_lux.wire.model.identity import HubIdToken

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.connection.client_generation import ClientGeneration
    from punt_lux.display.connection.client_registry import ClientRegistry
    from punt_lux.display.connection.connect_gates import ConnectGates
    from punt_lux.display.display_log import ErrorRecorder
    from punt_lux.wire.model import ConnectMessage
    from punt_lux.wire.model.identity import HubId

logger = logging.getLogger(__name__)

__all__ = ["ConnectHandling"]


@final
class ConnectHandling:
    """Turns a ``ConnectMessage`` into an identified peer, or refuses it.

    A refusal closes the connection before the peer can identify. A
    ``kind="terminal"`` dial passes the same gates and is handed to that Hub's
    terminal link without identifying: it preempts nothing and bears no content.
    A Hub that identifies under a ``HubId`` a live Hub already holds preempts it:
    the stale connection is ended and the new one becomes the owner. Preemption is
    keyed on ``HubId``, never on the declared name, so two Hubs sharing a name
    coexist.
    """

    _registry: ClientRegistry
    _gates: ConnectGates
    _record_error: ErrorRecorder
    _wall_clock: Callable[[], float]
    __slots__ = ("_gates", "_record_error", "_registry", "_wall_clock")

    def __new__(
        cls,
        *,
        registry: ClientRegistry,
        gates: ConnectGates,
        record_error: ErrorRecorder,
        wall_clock: Callable[[], float] = time.time,
    ) -> Self:
        self = super().__new__(cls)
        self._registry = registry
        self._gates = gates
        self._record_error = record_error
        self._wall_clock = wall_clock
        return self

    def handle(
        self, generation: ClientGeneration, message: ConnectMessage
    ) -> FrameDecision:
        """Decide what ``message`` from ``generation`` means."""
        name = message.name.strip()
        if not name:
            logger.warning("ConnectMessage with empty name -- ignored")
            return FrameDecision()
        try:
            hub = HubIdToken(message.hub_id).resolve()
        except ValueError:
            logger.warning("malformed hub_id=%r -- ignored", message.hub_id)
            return FrameDecision()
        refusal = self._gates.refusal(self._registry.sock_of(generation), message, hub)
        if refusal is not None:
            self._record_error("error", f"{refusal} (client={generation})", "connect")
            return FrameDecision(keep_open=False)
        if message.kind == "terminal":
            return FrameDecision(terminal_of=(hub,))
        return self._identify(
            generation, message.kind, name, hub, message.hub_instance_id
        )

    def _identify(
        self,
        generation: ClientGeneration,
        kind: Literal["hub", "test"],
        name: str,
        hub: HubId,
        instance_id: str,
    ) -> FrameDecision:
        stale = self._stale_hub(generation, kind, hub)
        previous = self._registry.identity_of(generation)
        if kind != "hub":
            self._note_test_probe(generation, name)
        self._registry.identify(
            generation, PeerIdentity(kind, name, hub, self._wall_clock())
        )
        logger.info("client %s identified as %r (kind=%s)", generation, name, kind)
        retired: tuple[ClientDeparted, ...] = ()
        if previous and previous.is_hub and (kind != "hub" or previous.hub != hub):
            retired = (
                ClientDeparted(generation, previous.hub, self._registry.live_hubs()),
            )
        if kind != "hub":
            return FrameDecision(arrivals=retired)
        sock = self._registry.sock_of(generation)
        transport = "TLS" if isinstance(sock, ssl.SSLSocket) else ""
        if sock.family == socket.AF_UNIX:
            transport = "Local"
        identified = ClientIdentified(generation, hub, instance_id, transport)
        return FrameDecision(ends=stale, arrivals=(*retired, identified))

    def _stale_hub(
        self,
        generation: ClientGeneration,
        kind: Literal["hub", "test"],
        hub: HubId,
    ) -> tuple[ClientGeneration, ...]:
        """Return the live Hub this one preempts, if any."""
        if kind != "hub":
            return ()
        held = self._registry.hub_generation(hub)
        if held is None or held == generation:
            return ()
        logger.info("preempting stale hub connection %s for hub_id=%r", held, hub)
        return (held,)

    def _note_test_probe(self, generation: ClientGeneration, name: str) -> None:
        """Warn and record that a read-only ``kind="test"`` peer identified."""
        pid = SocketOwner.peer_pid_of(self._registry.sock_of(generation))
        logger.warning(
            "test-kind connect: client=%s pid=%s name=%r", generation, pid, name
        )
        self._record_error(
            "warning", f"test-kind connect client={generation} name={name!r}", "connect"
        )
