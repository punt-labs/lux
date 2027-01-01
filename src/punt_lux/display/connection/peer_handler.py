"""PeerHandler -- the identity and acceptance rules the connection loop consults."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.connection.arrivals import (
    CallbackMenusArrived,
    ClientDeparted,
    ManifestArrived,
    MenusArrived,
    SceneArrived,
    ThemeArrived,
)
from punt_lux.display.connection.client_registry import ClientRegistry
from punt_lux.display.connection.connect_gates import ConnectGates
from punt_lux.display.connection.connect_handling import ConnectHandling
from punt_lux.display.connection.connection_queries import ConnectionQueries
from punt_lux.display.connection.frame_handler import FrameDecision
from punt_lux.wire.model import (
    CallbackMenuMessage,
    ConnectMessage,
    HubManifestMessage,
    MenuMessage,
    QueryRequest,
    SceneMessage,
    ThemeMessage,
)
from punt_lux.wire.model.identity import HubId

if TYPE_CHECKING:
    import socket
    from collections.abc import Callable

    from punt_lux.display.connection.arrivals import Arrival
    from punt_lux.display.connection.client_generation import ClientGeneration
    from punt_lux.display.display_log import DisplayLog, ErrorRecorder
    from punt_lux.wire.model import Message

__all__ = ["PeerHandler"]


@final
class PeerHandler:
    """Decides, for each decoded frame, the reply and what the render thread gets.

    Content from a client that has not identified is refused (a scene also ends
    the connection); a scene must come from a Hub, not a test probe; a manifest
    too. Every accepted content message becomes an arrival that names its Hub.
    Runs on the connection thread alone and imports nothing of the replica.
    """

    _registry: ClientRegistry
    _connect: ConnectHandling
    _queries: ConnectionQueries
    _record_error: ErrorRecorder
    _clock: Callable[[], float]
    __slots__ = ("_clock", "_connect", "_queries", "_record_error", "_registry")

    def __new__(
        cls,
        *,
        registry: ClientRegistry,
        connect: ConnectHandling,
        queries: ConnectionQueries,
        record_error: ErrorRecorder,
        clock: Callable[[], float] = time.monotonic,
    ) -> Self:
        self = super().__new__(cls)
        self._registry = registry
        self._connect = connect
        self._queries = queries
        self._record_error = record_error
        self._clock = clock
        return self

    @classmethod
    def standard(cls, log: DisplayLog) -> Self:
        """Build the handler a Display serves with: real gates, queries over ``log``."""
        registry = ClientRegistry()
        return cls(
            registry=registry,
            connect=ConnectHandling(
                registry=registry, gates=ConnectGates(), record_error=log.record_error
            ),
            queries=ConnectionQueries(registry=registry, log=log),
            record_error=log.record_error,
        )

    def admitted(self, generation: ClientGeneration, sock: socket.socket) -> None:
        """Record a freshly accepted client and the socket it connected on."""
        self._registry.admit(generation, sock)

    def is_hub(self, generation: ClientGeneration) -> bool:
        """Whether ``generation`` has identified as a Hub."""
        return self._registry.is_hub(generation)

    def generation_for_hub(self, hub_token: str) -> ClientGeneration | None:
        """Return the live Hub declaring ``hub_token``; ``None`` when there is none."""
        return self._registry.generation_for_token(hub_token)

    def departed(self, generation: ClientGeneration) -> tuple[Arrival, ...]:
        """Forget ``generation``; the render thread learns who left."""
        identity = self._registry.forget(generation)
        hub = None if identity is None else identity.hub
        return (ClientDeparted(generation, hub, self._registry.live_hubs()),)

    def handle(self, generation: ClientGeneration, message: Message) -> FrameDecision:
        """Decide the reply and the render-side arrivals for ``message``."""
        match message:
            case ConnectMessage():
                return self._connect.handle(generation, message)
            case SceneMessage():
                return self._scene(generation, message)
            case HubManifestMessage():
                return self._manifest(generation, message)
            case MenuMessage() | CallbackMenuMessage() | ThemeMessage():
                return self._content(generation, message)
            case QueryRequest(method="screenshot") if not self.is_hub(generation):
                return FrameDecision(
                    replies=(message.failed("screenshot requires a Hub"),)
                )
            case _:
                return self._queries.decide(generation, message)

    def _hub_of(self, generation: ClientGeneration) -> HubId:
        identity = self._registry.identity_of(generation)
        return HubId.stub() if identity is None else identity.hub

    def _scene(
        self, generation: ClientGeneration, message: SceneMessage
    ) -> FrameDecision:
        """Accept a scene from a Hub; turn away and close on anything else."""
        identity = self._registry.identity_of(generation)
        if identity is None or not identity.is_hub:
            reason = "unidentified" if identity is None else "test-kind"
            self._record_error(
                "error",
                f"{reason} connection (client={generation}) attempted a SceneMessage",
                "",
            )
            return FrameDecision(keep_open=False)
        arrival = SceneArrived(generation, identity.hub, message, self._clock())
        return FrameDecision(arrivals=(arrival,))

    def _manifest(
        self, generation: ClientGeneration, message: HubManifestMessage
    ) -> FrameDecision:
        """Accept a manifest from a Hub; ignore one from anything else."""
        identity = self._registry.identity_of(generation)
        if identity is None or not identity.is_hub:
            self._record_error(
                "error",
                f"non-hub connection (client={generation}) sent HubManifestMessage",
                "",
            )
            return FrameDecision()
        arrival = ManifestArrived(
            identity.hub, frozenset(message.scene_ids), self._registry.live_hubs()
        )
        return FrameDecision(arrivals=(arrival,))

    def _content(
        self,
        generation: ClientGeneration,
        message: MenuMessage | CallbackMenuMessage | ThemeMessage,
    ) -> FrameDecision:
        """Pass menus and theme on from an identified client; drop any other."""
        if self._registry.identity_of(generation) is None:
            self._record_error(
                "error",
                f"unidentified connection (client={generation}) attempted "
                f"{type(message).__name__}",
                "",
            )
            return FrameDecision()
        hub = self._hub_of(generation)
        match message:
            case MenuMessage():
                arrival: Arrival = MenusArrived(hub, message)
            case CallbackMenuMessage():
                arrival = CallbackMenusArrived(hub, message)
            case ThemeMessage():
                arrival = ThemeArrived(hub, message)
        return FrameDecision(arrivals=(arrival,))
