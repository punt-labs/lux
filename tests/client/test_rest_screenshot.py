"""The command line's screenshot request: how long it waits, what it says."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock

from punt_lux.client._rest_display import _DisplayRestOps
from punt_lux.client.rest_transport import HttpResponse
from punt_lux.kernel.display_defaults import DEFAULT_RECV_TIMEOUT
from punt_lux.wire.operations import OpError

if TYPE_CHECKING:
    import pytest


def _ops(body: bytes) -> tuple[_DisplayRestOps, MagicMock]:
    transport = MagicMock()
    transport.request.return_value = HttpResponse(status=200, body=body)
    return _DisplayRestOps(transport, {}), transport


def test_the_request_outwaits_the_hubs_queue_and_its_display_wait() -> None:
    ops, transport = _ops(b"{}")

    ops.screenshot()

    ((call,), _) = transport.request.call_args
    assert call.patience > 2 * DEFAULT_RECV_TIMEOUT


def test_an_invalid_body_never_puts_its_picture_in_the_reason_or_log(
    caplog: pytest.LogCaptureFixture,
) -> None:
    ops, _ = _ops(b'{"kind": "ok", "png": "SECRETPICTURE", "width": 4}')

    result = ops.screenshot()

    assert isinstance(result, OpError)
    assert "older version" in result.reason
    assert "`lux hub restart`" in result.reason
    assert "SECRETPICTURE" not in result.reason
    assert "height" in caplog.text
    assert "SECRETPICTURE" not in caplog.text
