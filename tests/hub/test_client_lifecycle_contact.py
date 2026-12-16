"""``ClientLifecycle.contact_logging_failure`` -- a renewal that must not raise."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import pytest

from punt_lux.hub.client_lifecycle import ClientLifecycle
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub import Hub
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.wire.model.scope import Scope

if TYPE_CHECKING:
    from collections.abc import Callable


def _lifecycle() -> ClientLifecycle:
    return HubStoreFactory(GraceSetting(GracePeriod.default()), hub=Hub()).lifecycle


def _scope() -> Scope:
    return Scope.in_process(ConnectionId("contact-logging"))


def _failing_contact(failure: Exception) -> Callable[[ClientLifecycle, Scope], None]:
    def contact(_self: ClientLifecycle, _scope: Scope) -> None:
        raise failure

    return contact


def test_a_renewal_that_works_renews_once(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[Scope] = []

    def record(_self: ClientLifecycle, scope: Scope) -> None:
        calls.append(scope)

    monkeypatch.setattr(ClientLifecycle, "contact", record)
    scope = _scope()

    _lifecycle().contact_logging_failure(scope)

    assert calls == [scope]


def test_a_failed_renewal_is_logged_with_its_traceback_and_not_raised(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(
        ClientLifecycle, "contact", _failing_contact(RuntimeError("store down"))
    )

    with caplog.at_level(logging.ERROR, logger="punt_lux.hub.client_lifecycle"):
        _lifecycle().contact_logging_failure(_scope())

    [record] = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert "lease renewal failed" in record.getMessage()
    assert record.exc_info is not None
    assert "contact-logging" not in record.getMessage()


def test_a_programmer_error_is_not_swallowed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        ClientLifecycle, "contact", _failing_contact(ProgrammerError("broken"))
    )

    with pytest.raises(ProgrammerError):
        _lifecycle().contact_logging_failure(_scope())
