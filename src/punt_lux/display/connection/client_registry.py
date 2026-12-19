"""ClientRegistry -- every live client, keyed by generation."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    import socket
    from collections.abc import Callable

    from punt_lux.display.connection.client_generation import ClientGeneration
    from punt_lux.display.connection.peer_identity import PeerIdentity
    from punt_lux.wire.model.identity import HubId

__all__ = ["ClientRegistry"]


@final
class ClientRegistry:
    """Holds each admitted client's socket and, once known, its identity.

    Keyed by generation, never by file descriptor, so a client that left cannot
    be mistaken for a new one that took its descriptor. Touched only by the
    connection thread.
    """

    _socks: dict[ClientGeneration, socket.socket]
    _identities: dict[ClientGeneration, PeerIdentity]
    __slots__ = ("_identities", "_socks")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._socks = {}
        self._identities = {}
        return self

    def admit(self, generation: ClientGeneration, sock: socket.socket) -> None:
        """Record a freshly accepted client, not yet identified."""
        self._socks[generation] = sock

    def sock_of(self, generation: ClientGeneration) -> socket.socket:
        """Return the socket ``generation`` was admitted with.

        Raises:
            KeyError: ``generation`` was never admitted or has been forgotten.
        """
        return self._socks[generation]

    def identify(self, generation: ClientGeneration, identity: PeerIdentity) -> None:
        """Record (or update) who ``generation`` declared itself to be."""
        self._identities[generation] = identity

    def identity_of(self, generation: ClientGeneration) -> PeerIdentity | None:
        """Return the identity of ``generation``; ``None`` before it identifies."""
        return self._identities.get(generation)

    def is_hub(self, generation: ClientGeneration) -> bool:
        """Whether ``generation`` has identified as a Hub."""
        identity = self._identities.get(generation)
        return identity is not None and identity.is_hub

    def hub_generation(self, hub: HubId) -> ClientGeneration | None:
        """Return the live Hub declaring ``hub``; ``None`` when there is none."""
        return next(
            (g for g, who in self._identities.items() if who.is_hub_declaring(hub)),
            None,
        )

    def generation_for_token(self, token: str) -> ClientGeneration | None:
        """Return the live Hub with wire token ``token``; a test probe never matches."""
        return next(
            (g for g, who in self._identities.items() if who.is_hub_with_token(token)),
            None,
        )

    def live_hubs(self) -> frozenset[HubId]:
        """Return the identity of every connected Hub."""
        return frozenset(who.hub for who in self._identities.values() if who.is_hub)

    def forget(self, generation: ClientGeneration) -> PeerIdentity | None:
        """Drop ``generation``; return what it had declared, if anything."""
        self._socks.pop(generation, None)
        return self._identities.pop(generation, None)

    def report(
        self, wall_clock: Callable[[], float], **_params: object
    ) -> dict[str, object]:
        """Return the identified clients in the list-clients query's format."""
        now = wall_clock()
        return {
            "clients": [
                {
                    "connection_id": generation.value,
                    "name": who.name,
                    "connected_seconds": round(now - who.connect_time, 1),
                }
                for generation, who in self._identities.items()
            ]
        }
