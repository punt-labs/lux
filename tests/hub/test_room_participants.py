"""Client lifetimes are opaque, scoped and independent of the user's labels."""

from __future__ import annotations

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.hub.room_participants import RoomParticipants
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.terminal_origin import TerminalOrigin


def test_contacts_do_not_grant_a_seat_or_export_helpers() -> None:
    now = 1.0
    store = HubStoreFactory(GraceSetting(GracePeriod.default()), clock=lambda: now)
    people = RoomParticipants(store.clients)
    caller = Scope.in_process(ConnectionId("writer"))
    assert not people.observe(caller)
    identity = ClientIdentity(kind="cli", name="private", lease_ttl=30)
    store.lifecycle.identify(caller.connection_id, identity, UNOBSERVED)
    assert not people.observe(Scope.on_behalf_of(caller.connection_id))
    assert not people.observe(caller.from_provider("provider"))
    a = caller.from_terminal(TerminalOrigin("0a1b2c3d.1"))
    b = caller.from_terminal(TerminalOrigin("0a1b2c3d.2"))
    assert people.observe(a) and people.observe(b)
    assert not people.observe(a)
    assert not list(people.residents(lambda _: None))
    helper = Scope.in_process(ConnectionId("daemon"))
    store.lifecycle.identify(
        helper.connection_id, ClientIdentity.terminal_daemon(30), UNOBSERVED
    )
    people.observe(helper)
    people.bind_layout("a" * 32)
    residents = list(people.residents(lambda _: "blue"))
    assert len(residents) == 2
    assert residents[0][0] != residents[1][0]
    now += 31
    assert not list(people.residents(lambda _: "blue"))
