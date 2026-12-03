"""A relayed request is accepted only for the operations and fields served."""

from __future__ import annotations

import pytest

from punt_lux.client.request_server import RequestRefusedError
from punt_lux.pty.relayed_request import RelayedRequest
from punt_lux.wire.stream.new_request import NewRequest
from punt_lux.wire.stream.session_requests import KillRequest, ListRequest


def test_each_served_operation_becomes_its_daemon_request() -> None:
    assert isinstance(
        RelayedRequest("terminal", "new", {"token": "abc"}).control_request(),
        NewRequest,
    )
    assert isinstance(
        RelayedRequest("terminal", "ls", {}).control_request(), ListRequest
    )
    assert isinstance(
        RelayedRequest("terminal", "kill", {"session": "t0.1"}).control_request(),
        KillRequest,
    )


@pytest.mark.parametrize(
    ("service", "operation"), [("album", "ls"), ("terminal", "rename")]
)
def test_another_service_or_operation_is_not_found(
    service: str, operation: str
) -> None:
    with pytest.raises(RequestRefusedError) as refused:
        RelayedRequest(service, operation, {}).control_request()
    assert refused.value.code == "not_found"


def test_a_field_the_operation_does_not_take_is_invalid() -> None:
    with pytest.raises(RequestRefusedError) as refused:
        RelayedRequest("terminal", "ls", {"x": 1}).control_request()
    assert refused.value.code == "invalid_request"
