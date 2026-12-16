"""``ClientLifecycle.contact`` renews a contact's lease and pays what a revival owes.

A Hub-internal act under an owner's name is not the owner reaching the Hub, so it
renews nothing. A failure paying what a revival owes the Hub (the menu announcement,
the scene retitle) is raised, never swallowed: a session revived but never announced
must not pass silently.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

import pytest

from punt_lux.hub.client_lifecycle import ClientLifecycle
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub import Hub
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.hub.presence_writes import PresenceWrites
from punt_lux.kernel.client_host import ClientHost
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.scope import Scope

if TYPE_CHECKING:
    from punt_lux.hub.session_write import SessionWrite


def _lifecycle() -> ClientLifecycle:
    return HubStoreFactory(GraceSetting(GracePeriod.default()), hub=Hub()).lifecycle


def _record_renewals(
    monkeypatch: pytest.MonkeyPatch, answer: SessionWrite | None
) -> list[ConnectionId]:
    """Replace the lease renewal with a recorder that answers ``answer``."""
    renewed: list[ConnectionId] = []

    def renew(
        _self: PresenceWrites, connection_id: ConnectionId, _host: ClientHost
    ) -> SessionWrite | None:
        renewed.append(connection_id)
        return answer

    monkeypatch.setattr(PresenceWrites, "renew_if_registered", renew)
    return renewed


def test_a_contact_renews_its_own_lease_once(monkeypatch: pytest.MonkeyPatch) -> None:
    renewed = _record_renewals(monkeypatch, None)
    scope = Scope.in_process(ConnectionId("contact-renews"))

    _lifecycle().contact(scope)

    assert renewed == [scope.connection_id]


def test_a_hub_internal_act_under_an_owners_name_renews_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    renewed = _record_renewals(monkeypatch, None)

    _lifecycle().contact(Scope.on_behalf_of(ConnectionId("owner")))

    assert renewed == []


def test_a_failure_paying_what_a_revival_owes_propagates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _record_renewals(monkeypatch, cast("SessionWrite", object()))

    def settle(
        _self: ClientLifecycle, _connection_id: ConnectionId, _write: SessionWrite
    ) -> None:
        msg = "announce bookkeeping broke"
        raise AttributeError(msg)

    monkeypatch.setattr(ClientLifecycle, "_settle", settle)

    with pytest.raises(AttributeError, match="announce bookkeeping broke"):
        _lifecycle().contact(Scope.in_process(ConnectionId("revival")))


def test_a_failing_lease_renewal_propagates(monkeypatch: pytest.MonkeyPatch) -> None:
    def renew(
        _self: PresenceWrites, _connection_id: ConnectionId, _host: ClientHost
    ) -> SessionWrite | None:
        msg = "renewal bug"
        raise RuntimeError(msg)

    monkeypatch.setattr(PresenceWrites, "renew_if_registered", renew)

    with pytest.raises(RuntimeError, match="renewal bug"):
        _lifecycle().contact(Scope.in_process(ConnectionId("renewal-bug")))
