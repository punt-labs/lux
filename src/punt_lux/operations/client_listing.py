"""ClientListing — build the session facts ``list_clients`` and Details report.

Reading the Hub's session registry into introspection shapes is one cohesive
concern, distinct from :class:`~punt_lux.operations.scene_listing.SceneListing`
or walking one scene's element tree (``QueryOperations._inspect``).
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Self, final

from punt_lux.operations.client_facts import ClientFacts
from punt_lux.operations.scene_listing import SceneListing
from punt_lux.wire.operations.query_clients import ClientList, HubClient

if TYPE_CHECKING:
    from punt_lux.hub.client_session import ClientSession
    from punt_lux.hub.hub import Hub
    from punt_lux.hub.hub_clients import HubClientRegistry
    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.hub.named_sessions import NamedSession
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.operations.hub_collaborators import InboxDepth

__all__ = ["ClientListing"]

# What a client the menu never named is called -- one the Hub holds a session for
# that declared no identity.
_UNNAMED = "client"


@final
class ClientListing:
    """Every connected client's facts, read from the authoritative session registry."""

    _display: HubDisplay
    _clients: HubClientRegistry
    _hub: Hub
    _inbox_depth: InboxDepth
    __slots__ = ("_clients", "_display", "_hub", "_inbox_depth")

    def __new__(
        cls,
        display: HubDisplay,
        clients: HubClientRegistry,
        hub: Hub,
        inbox_depth: InboxDepth,
    ) -> Self:
        self = super().__new__(cls)
        self._display = display
        self._clients = clients
        self._hub = hub
        self._inbox_depth = inbox_depth
        return self

    def read(self) -> ClientList:
        """List the Hub's sessions with the identity each declared and its age.

        Ages come off the monotonic clock the sessions were stamped with, so
        ``connected_seconds`` never goes negative under a wall-clock step.
        """
        now = time.monotonic()
        return ClientList(
            clients=[
                self._client(entry, now)
                for entry in self._clients.live_sessions().items()
            ],
            hub_host=self._hub.hostname,
        )

    def delivery(self, connection_id: ConnectionId) -> ClientList:
        """Read one live connection without enumerating its scenes in other Rooms."""
        session = self._clients.live_sessions().get(connection_id)
        if session is None:
            return ClientList(clients=[])
        return ClientList(
            clients=[
                self._client(
                    (connection_id, session), time.monotonic(), delivery_only=True
                )
            ]
        )

    def named(self, connection_id: ConnectionId) -> NamedSession | None:
        """Read one connection's live session and menu name together, or ``None``."""
        return self._clients.named_sessions().named(connection_id, _UNNAMED)

    def facts(self, named: NamedSession) -> ClientFacts:
        """Return one session's facts — what Details renders and :meth:`read` lists."""
        client = self._client((named.connection_id, named.session), time.monotonic())
        return ClientFacts(client, self._hub.hostname)

    def _client(
        self,
        entry: tuple[ConnectionId, ClientSession],
        now: float,
        *,
        delivery_only: bool = False,
    ) -> HubClient:
        """Build one session's read shape from the authoritative Hub state.

        ``owned_scenes`` is stripped to each caller's own local id here, at
        the introspection boundary — the same composed store key
        ``inspect_scene``/``update``/``clear`` require callers to compose
        themselves. Reporting the raw composed key would hand an agent a
        value that separator-rejects on every write path that takes it back.
        """
        connection_id, session = entry
        return HubClient(
            connection_id=str(connection_id),
            identity=session.identity,
            connected_seconds=round(session.age(now), 1),
            lease=session.lease_term,
            subscribed_topics=sorted(
                str(topic) for topic in self._hub.topics_for(connection_id)
            ),
            owned_scenes=[]
            if delivery_only
            else sorted(
                {
                    SceneListing.local_id_of(s)
                    for s, _ in self._display.elements_owned_by(connection_id)
                }
            ),
            writer_bound=self._hub.has_writer(connection_id),
            inbox_depth=self._inbox_depth(connection_id),
            client_hosts=session.client_hosts.names,
        )
