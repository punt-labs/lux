"""disconnect_connection cleans the session but leaves its scenes standing.

A session's UI outlives the session (ruling: scenes survive session death). The
lifecycle entry point departs the connection as a Hub client — cascading the
full departure through ``ClientLifecycle.depart`` (registry, ownership,
subscriptions, writer, and the connection's registered transport sink) — but
it does NOT tear down the scenes the connection installed, so nothing is
blanked and there is no repaint to mark. Removal is a later, explicit act: a
user closing the frame, an agent clearing, or a frame TTL expiring.
"""

from __future__ import annotations

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub import Hub
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.hub.lifecycle import disconnect_connection
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.scope import Scope

_CONN = ConnectionId("c1")


def test_disconnect_leaves_the_sessions_scenes_standing() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()), hub=Hub())
    store = factory.display
    lifecycle = factory.lifecycle
    clients = factory.clients
    lifecycle.arrive(_CONN, UNOBSERVED)
    store.replace_scene(
        Scope.in_process(_CONN), SceneId("s1"), [TextElement(id="s1-root", content="x")]
    )
    store.replace_scene(
        Scope.in_process(_CONN), SceneId("s2"), [TextElement(id="s2-root", content="y")]
    )

    disconnect_connection(_CONN, lifecycle=lifecycle)

    # Scenes survive session death — still installed, still owned by the id that
    # can later remove them (frame-close, clear, TTL).
    assert store.scene_roots(SceneId("s1"))
    assert store.scene_roots(SceneId("s2"))
    # The session leaves the client registry.
    assert not (clients.session_of(_CONN) is not None)


def test_disconnect_of_an_unknown_connection_is_a_noop() -> None:
    """A connection that never registered simply departs no one."""
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()), hub=Hub())
    lifecycle = factory.lifecycle
    clients = factory.clients

    disconnect_connection(_CONN, lifecycle=lifecycle)  # must not raise

    assert not (clients.session_of(_CONN) is not None)


def test_disconnect_fires_the_connections_registered_transport_sink() -> None:
    """The cascade's transport-sink leg still fires, now via HubDisplay itself."""
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()), hub=Hub())
    lifecycle = factory.lifecycle
    lifecycle.arrive(_CONN, UNOBSERVED)
    released: list[ConnectionId] = []

    def _sink(connection_id: ConnectionId) -> None:
        released.append(connection_id)

    lifecycle.bind_sink(_CONN, _sink)

    disconnect_connection(_CONN, lifecycle=lifecycle)

    assert released == [_CONN]
