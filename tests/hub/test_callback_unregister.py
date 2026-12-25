"""Withdrawing a menu entry: the caller's own only, and the click that races it."""

from __future__ import annotations

from punt_lux.client._rest_transport import _RestTransport
from punt_lux.hub.callback_hold import CallbackRouter
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.session_callback import CallbackInvocation, SessionCallback
from punt_lux.wire.operations import Ok
from tests.client.test_rest_transport import SurfaceTransport
from tests.rest._fakes import DEFAULT_IDENTITY_MODEL, make_client

_MINE = ConnectionId("mine")
_OTHER = ConnectionId("other")
_ENTRY = SessionCallback(id="launcher:htop", label="htop")


class Leg:
    def wake(self) -> None:
        """Presence is all these tests need."""


def _hub() -> tuple[HubStoreFactory, CallbackRouter]:
    hub = HubStoreFactory(GraceSetting(GracePeriod.default()))
    for connection, name in ((_MINE, "mine"), (_OTHER, "other")):
        identity = ClientIdentity(kind="app", name=name, repo=f"/w/{name}")
        hub.lifecycle.attach(connection, identity, Leg(), UNOBSERVED)
        hub.lifecycle.register_callback(connection, _ENTRY, UNOBSERVED)
    return hub, CallbackRouter(hub.clients)


def _click(connection: ConnectionId) -> CallbackInvocation:
    return CallbackInvocation(connection_id=connection, callback_id=_ENTRY.id)


def test_one_client_cannot_withdraw_another_clients_entry() -> None:
    hub, router = _hub()
    hub.lifecycle.unregister_callback(_MINE, _ENTRY.id, UNOBSERVED)
    assert router.route(_click(_MINE)) == "unknown_callback"
    assert router.route(_click(_OTHER)) == "routed"


def test_a_click_routed_before_the_withdrawal_is_still_delivered() -> None:
    hub, router = _hub()
    assert router.route(_click(_MINE)) == "routed"
    hub.lifecycle.unregister_callback(_MINE, _ENTRY.id, UNOBSERVED)
    assert [c.callback_id for c in router.take(_MINE)] == [_ENTRY.id]


def test_withdrawing_an_entry_that_is_not_there_is_ok() -> None:
    surface = make_client()  # no listen leg
    rest = _RestTransport(SurfaceTransport(surface), DEFAULT_IDENTITY_MODEL)
    assert rest.unregister_callback("launcher:htop") == Ok()
