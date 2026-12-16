"""``ClientLifecycle.contact_logging_failure`` -- a renewal that must not raise.

Only the lease-store renewal is forgiven. What a revival owes the rest of the Hub
(the menu announcement, the scene retitle) is not: its failure propagates.
"""

from __future__ import annotations

import logging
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
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.wire.model.scope import Scope

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.hub.session_write import SessionWrite

_LABEL = "recv with no inbox"


def _lifecycle() -> ClientLifecycle:
    return HubStoreFactory(GraceSetting(GracePeriod.default()), hub=Hub()).lifecycle


def _scope() -> Scope:
    return Scope.in_process(ConnectionId("contact-logging"))


def _failing_store(
    failure: Exception,
) -> Callable[[PresenceWrites, ConnectionId, ClientHost], SessionWrite | None]:
    def renew(
        _self: PresenceWrites, _connection_id: ConnectionId, _host: ClientHost
    ) -> SessionWrite | None:
        raise failure

    return renew


def test_a_renewal_that_works_renews_once(monkeypatch: pytest.MonkeyPatch) -> None:
    renewed: list[ConnectionId] = []

    def renew(
        _self: PresenceWrites, connection_id: ConnectionId, _host: ClientHost
    ) -> SessionWrite | None:
        renewed.append(connection_id)
        return None

    monkeypatch.setattr(PresenceWrites, "renew_if_registered", renew)
    scope = _scope()

    _lifecycle().contact_logging_failure(scope, _LABEL)

    assert renewed == [scope.connection_id]


def test_a_failed_store_renewal_is_logged_with_its_label_and_not_raised(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(
        PresenceWrites, "renew_if_registered", _failing_store(RuntimeError("down"))
    )

    with caplog.at_level(logging.ERROR, logger="punt_lux.hub.presence_writes"):
        _lifecycle().contact_logging_failure(_scope(), _LABEL)

    [record] = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert record.getMessage() == f"lease renewal failed during {_LABEL}"
    assert record.name == "punt_lux.hub.presence_writes"
    assert record.exc_info is not None
    assert "contact-logging" not in record.getMessage()


def test_a_programmer_error_from_the_store_is_not_swallowed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        PresenceWrites, "renew_if_registered", _failing_store(ProgrammerError("bad"))
    )

    with pytest.raises(ProgrammerError):
        _lifecycle().contact_logging_failure(_scope(), _LABEL)


def test_a_failure_paying_what_a_revival_owes_propagates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def renew(
        _self: PresenceWrites, _connection_id: ConnectionId, _host: ClientHost
    ) -> SessionWrite | None:
        return cast("SessionWrite", object())

    def settle(
        _self: ClientLifecycle, _connection_id: ConnectionId, _write: SessionWrite
    ) -> None:
        msg = "announce bookkeeping broke"
        raise AttributeError(msg)

    monkeypatch.setattr(PresenceWrites, "renew_if_registered", renew)
    monkeypatch.setattr(ClientLifecycle, "_settle", settle)

    with pytest.raises(AttributeError, match="announce bookkeeping broke"):
        _lifecycle().contact_logging_failure(_scope(), _LABEL)


def test_a_hub_internal_act_under_an_owners_name_renews_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        PresenceWrites, "renew_if_registered", _failing_store(RuntimeError("down"))
    )

    _lifecycle().contact_logging_failure(
        Scope.on_behalf_of(ConnectionId("owner")), _LABEL
    )
