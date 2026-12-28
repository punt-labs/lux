"""OwnerLegs — find the listen leg of a frame's owner, if it carries typed requests."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, Self, final, runtime_checkable

if TYPE_CHECKING:
    from punt_lux.hub.client_calls import PendingCall
    from punt_lux.hub.hub_clients import HubClientRegistry
    from punt_lux.kernel.connection_id import ConnectionId

__all__ = ["OwnerLegs", "RelayLeg"]


@runtime_checkable
class RelayLeg(Protocol):
    """A listen leg that carries typed requests to its client."""

    def relay(
        self, service: str, operation: str, payload: dict[str, object]
    ) -> PendingCall:
        """Send a request to the client and return the call to await."""
        ...


@final
class OwnerLegs:
    """Looks an owner's connection up in the client registry."""

    _clients: HubClientRegistry
    __slots__ = ("_clients",)

    def __new__(cls, clients: HubClientRegistry) -> Self:
        self = super().__new__(cls)
        self._clients = clients
        return self

    def of(self, owner: ConnectionId) -> RelayLeg | None:
        """Return ``owner``'s leg if it holds one to ask, else None."""
        session = self._clients.session_of(owner)
        if session is None or not session.takes_end_requests:
            return None
        leg = session.listener
        return leg if isinstance(leg, RelayLeg) else None
