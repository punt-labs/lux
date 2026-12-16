"""``disconnect_connection`` releases the MCP inbox via the registered sink.

The lifecycle cascade owns no transport state of its own. A transport binds
its own per-connection cleanup once, at connect time
(:class:`~punt_lux.hub.departure_sinks.DepartureSinks`), so resources
held outside the domain — the per-session MCP inbox queue, file handles,
etc. — are released in the same cascade rather than leaking until process
exit.
"""

from __future__ import annotations

import asyncio

from punt_lux.hub import inbox
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub import Hub
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.hub.lifecycle import disconnect_connection
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.messages.observer import ObserverMessage


def test_drop_session_releases_inbox_queue() -> None:
    """``drop_session`` purges the per-connection inbox entry."""
    connection_id = ConnectionId("drop-session-1")
    q = inbox.inbox_for(connection_id)
    q.put(ObserverMessage(topic="t", payload={}))

    inbox.drop_session(connection_id)

    fresh = inbox.inbox_for(connection_id)
    assert fresh is not q
    assert asyncio.run(fresh.take(0.0)) is None  # the fresh inbox holds nothing


def test_disconnect_cascade_fires_a_registered_sink() -> None:
    """The cascade's transport-sink leg fires whatever sink was bound."""
    connection_id = ConnectionId("cascade-sink-1")
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()), hub=Hub())
    lifecycle = factory.lifecycle
    lifecycle.arrive(connection_id, UNOBSERVED)
    invocations: list[ConnectionId] = []

    def _sink(conn: ConnectionId) -> None:
        invocations.append(conn)

    lifecycle.bind_sink(connection_id, _sink)

    disconnect_connection(connection_id, lifecycle=lifecycle)

    assert invocations == [connection_id]


def test_disconnect_cascade_drops_real_inbox() -> None:
    """Bound to ``inbox.drop_session``, the cascade releases the real inbox."""
    connection_id = ConnectionId("cascade-inbox-1")
    original = inbox.inbox_for(connection_id)
    original.put(ObserverMessage(topic="t", payload={}))
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()), hub=Hub())
    lifecycle = factory.lifecycle
    lifecycle.bind_sink(connection_id, inbox.drop_session)

    disconnect_connection(connection_id, lifecycle=lifecycle)

    fresh = inbox.inbox_for(connection_id)
    assert fresh is not original
