"""Local, ephemeral participant IDs. No names or client keys cross the mesh."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final
from uuid import uuid4

from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.terminal_origin import TerminalOrigin

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Mapping

    from punt_lux.hub.client_session import ClientSession
    from punt_lux.hub.hub_clients import HubClientRegistry
    from punt_lux.kernel.connection_id import ConnectionId


@final
class RoomParticipants:
    """Associate an observed origin with one local connection lifetime."""

    _clients: HubClientRegistry
    _contacts: dict[tuple[ConnectionId, str], tuple[float, str]]
    _layout: str
    __slots__ = ("_clients", "_contacts", "_layout")

    def __new__(cls, clients: HubClientRegistry) -> Self:
        self = super().__new__(cls)
        self._clients = clients
        self._contacts = {}
        self._layout = ""
        return self

    def bind_layout(self, layout: str) -> None:
        """Prevent a second layout from correlating a surviving client's ID."""
        if layout == self._layout:
            return
        self._layout = layout
        self._contacts = {
            key: (connected, uuid4().hex)
            for key, (connected, _) in self._contacts.items()
        }

    def observe(self, scope: Scope) -> bool:
        """Record an actual caller, never a service acting for another client."""
        if not scope.is_contact or scope.files_session:
            return False
        client = self._clients.session_of(scope.connection_id)
        if client is None:
            return False
        key = scope.connection_id, scope.origin.session
        prior = self._contacts.get(key)
        if prior and prior[0] == client.connected_at:
            return False
        self._contacts[key] = client.connected_at, uuid4().hex
        return True

    def outside(self, owner: ConnectionId) -> None:
        """Count user-placed outside windows as contacts without a terminal."""
        self.observe(Scope.in_process(owner))

    def forget(self, owner: ConnectionId) -> None:
        """Retire every origin when its connection leaves, even on quick reuse."""
        for key in tuple(self._contacts):
            if key[0] == owner:
                del self._contacts[key]

    def residents(
        self, resolve: Callable[[Scope], str | None]
    ) -> Iterator[tuple[str, str, str]]:
        """Yield opaque lifetime, local label and Room for each confirmed client."""
        for _, lifetime, name, room in self._confirmed(
            self._clients.live_sessions(), resolve
        ):
            yield lifetime, name, room

    def client_rooms(
        self,
        live: Mapping[ConnectionId, ClientSession],
        resolve: Callable[[Scope], str | None],
    ) -> dict[ConnectionId, str]:
        """Report only unambiguous Rooms when a connection spans terminals."""
        rooms: dict[ConnectionId, str] = {}
        for owner, _, _, room in self._confirmed(live, resolve):
            if rooms.setdefault(owner, room) != room:
                rooms[owner] = ""
        return rooms

    def roster(
        self, room: str, resolve: Callable[[Scope], str | None]
    ) -> tuple[str, ...]:
        """Name only the local participants confirmed in the requested Room."""
        return tuple(
            sorted(name for _, name, here in self.residents(resolve) if here == room)
        )

    def placements(self, resolve: Callable[[Scope], str | None]) -> dict[str, str]:
        """Use only opaque lifetime tokens for mesh presence."""
        return {token: room for token, _, room in self.residents(resolve)}

    def _confirmed(
        self,
        live: Mapping[ConnectionId, ClientSession],
        resolve: Callable[[Scope], str | None],
    ) -> Iterator[tuple[ConnectionId, str, str, str]]:
        for key, (connected, lifetime) in tuple(self._contacts.items()):
            owner, terminal = key
            client = live.get(owner)
            if not client or client.connected_at != connected:
                del self._contacts[key]
                continue
            identity = client.identity
            if identity and identity.kind not in ("cli", "mcp-session"):
                continue
            scope = Scope.in_process(owner).from_terminal(TerminalOrigin(terminal))
            if room := resolve(scope):
                yield (
                    owner,
                    lifetime,
                    identity.name if identity else "MCP session",
                    room,
                )
