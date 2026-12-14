"""MenuArming — the menu_set precondition: identified, inbox armed.

Admit an identified session (arming its inbox writer and the Hub's shared menu
sink) and refuse an anonymous or unregistered one — nothing anonymous owns a menu
item.
"""

from __future__ import annotations

from typing import Self, final

from punt_lux.hub.client_lifecycle import ClientLifecycle
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.hub.null_dirty_marker import NullDirtyMarker
from punt_lux.kernel.client_host import UNOBSERVED, ClientHost
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations.menu_arming import MenuArming
from punt_lux.operations.menu_arming_deps import MenuArmingDeps
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.scope import Scope


@final
class _CallSpy:
    """Records the connections it was called for — an inbox or departure arm."""

    armed: list[ConnectionId]
    __slots__ = ("armed",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.armed = []
        return self

    def __call__(
        self, connection_id: ConnectionId, _host: ClientHost = UNOBSERVED
    ) -> None:
        self.armed.append(connection_id)


def _armed(writer: _CallSpy, departure: _CallSpy) -> tuple[HubStoreFactory, MenuArming]:
    """A store whose shared menu sink is ``departure``, and an arming over it."""
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    lifecycle = factory.lifecycle
    clients = factory.clients
    lifecycle.present_as(NullDirtyMarker(), departure)
    return factory, MenuArming(MenuArmingDeps(lifecycle, clients, writer))


def test_admits_an_identified_session_and_arms_its_inbox_and_departure() -> None:
    writer, departure = _CallSpy(), _CallSpy()
    factory, arming = _armed(writer, departure)
    lifecycle = factory.lifecycle
    conn = ConnectionId("agent")
    lifecycle.identify(
        conn, ClientIdentity(kind="mcp-session", name="agent"), UNOBSERVED
    )

    assert arming.admit(Scope.in_process(conn)) is True
    assert writer.armed == [conn]
    # D2: admitting a menu owner also arms the shared menu sink, so every
    # departure trigger (not only the graceful leg) withdraws the bar.
    lifecycle.depart(conn)
    assert departure.armed == [conn]


def test_refuses_an_anonymous_session_and_arms_nothing() -> None:
    writer, departure = _CallSpy(), _CallSpy()
    factory, arming = _armed(writer, departure)
    lifecycle = factory.lifecycle
    conn = ConnectionId("anon")
    lifecycle.arrive(conn, UNOBSERVED)  # registered, but never identified

    assert arming.admit(Scope.in_process(conn)) is False
    lifecycle.depart(conn)
    assert writer.armed == []
    assert departure.armed == []


def test_refuses_an_unregistered_session() -> None:
    writer, departure = _CallSpy(), _CallSpy()
    _display, arming = _armed(writer, departure)

    assert arming.admit(Scope.in_process(ConnectionId("never"))) is False
    assert writer.armed == []
    assert departure.armed == []


def test_admitting_on_behalf_of_a_lapsed_owner_does_not_revive_it() -> None:
    clock = _Clock()
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()), clock)
    arming = MenuArming(MenuArmingDeps(factory.lifecycle, factory.clients, _CallSpy()))
    conn = ConnectionId("quiet")
    factory.lifecycle.identify(
        conn, ClientIdentity(kind="mcp-session", name="quiet"), UNOBSERVED
    )
    clock.advance(1_000_000.0)

    arming.admit(Scope.on_behalf_of(conn))

    assert conn not in factory.clients.live_sessions()


def test_no_lease_is_renewed_except_through_a_scope() -> None:
    assert not hasattr(ClientLifecycle, "renew")


@final
class _Clock:
    """A hand-advanced clock, so a lease lapses on cue."""

    _now: float
    __slots__ = ("_now",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._now = 0.0
        return self

    def __call__(self) -> float:
        return self._now

    def advance(self, seconds: float) -> None:
        self._now += seconds
