"""A Display the Hub refuses is reported with the refusal, not as absent."""

from __future__ import annotations

import socket
from typing import TYPE_CHECKING, cast

import pytest

from punt_lux.client.rest_reply import RestReply
from punt_lux.client.rest_transport import HttpResponse
from punt_lux.commands._faults import render_fault
from punt_lux.hub.handshake_connector import HandshakeConnector
from punt_lux.operations.display_connection import HubDisplayConnection
from punt_lux.tools.tools import _fault_or
from punt_lux.wire.model import ReadyMessage, send_message
from punt_lux.wire.operations import OpError, Pong
from tests.rest._fakes import make_client

if TYPE_CHECKING:
    from punt_lux.hub.display_peripheral_port import DisplayPeripheralPort

_RESTART = "`lux display restart`"


class _OldDisplay:
    """A registry whose every dial meets a Display on an older protocol."""

    is_connected = False

    def asks(self) -> object:
        ours, theirs = socket.socketpair()
        with ours, theirs:
            send_message(theirs, ReadyMessage(version="0.10"))
            return HandshakeConnector(name="lux", kind="test").complete_handshake(
                ours, "old-display", 1
            )


def _port(*, is_running: bool = True) -> HubDisplayConnection:
    return HubDisplayConnection(
        is_running=lambda: is_running,
        clients=cast("DisplayPeripheralPort", _OldDisplay()),
    )


@pytest.mark.parametrize("call", ["ping", "query"])
def test_the_operation_error_carries_the_refusal(call: str) -> None:
    port = _port()
    reply = port.ping(1.0) if call == "ping" else port.query("get_theme", {})
    error = reply.resolve()
    assert isinstance(error, OpError)
    assert error.code == "display_unavailable"
    assert _RESTART in error.reason


@pytest.mark.parametrize("method_path", [("GET", "/display/ping"), ("GET", "/display")])
def test_rest_and_the_cli_and_mcp_lines_show_the_refusal(
    method_path: tuple[str, str],
) -> None:
    response = make_client(display_port=_port()).request(*method_path)
    assert response.status_code == 503, response.text
    assert _RESTART in response.json()["detail"]
    error = RestReply(
        HttpResponse(status=response.status_code, body=response.content)
    ).read(Pong)
    assert isinstance(error, OpError)
    assert error.code == "display_unavailable"
    cli = render_fault(error).text
    assert cli.startswith("error: ")
    assert _RESTART in cli
    assert _fault_or(error, str) == cli


def test_an_absent_display_keeps_the_plain_message() -> None:
    error = _port(is_running=False).query("get_theme", {}).resolve()
    assert error == OpError(code="display_unavailable", reason="display is not running")
    assert isinstance(error, OpError)
    assert render_fault(error).text == "not running"
    assert _fault_or(error, str) == "not running"
