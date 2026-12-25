"""A matching Display without Hub dial metadata cannot establish stability."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import MagicMock, patch

import pytest

from punt_lux.service import DISPLAY_SPEC
from punt_lux.service._display_restart_attempt import ReadinessError, RestartAttempt
from punt_lux.service._display_restart_scope import DisplayRestartScope
from punt_lux.service._hub_display_facts import HubDisplayFacts


@pytest.mark.parametrize("identity", [None, "", "hub-dial"])
def test_a_matching_process_must_name_its_dial(identity: str | None) -> None:
    response = MagicMock(status=200)
    response.read.return_value = json.dumps(
        {
            "backend": "opengl",
            "window_width": 800,
            "window_height": 600,
            "fps": 60,
            "pid": 502,
            "uptime_seconds": 1,
            "protocol_version": "3",
            "element_kinds": 25,
            "hub_connection_id": identity,
        }
    ).encode()
    facts = HubDisplayFacts.read(response)
    assert facts is not None
    if identity:
        assert facts.identity(502) == identity
    else:
        with pytest.raises(ConnectionError, match="restart Hub"):
            facts.identity(502)


_REFUSAL = (
    "Run `lux hub restart` on the Hub's host. "
    "The Display speaks protocol 0.12; the Hub speaks 0.11."
)


def _failure(status: int, body: bytes) -> str:
    response = MagicMock(status=status)
    response.read.return_value = body
    with pytest.raises(ConnectionError) as caught:
        HubDisplayFacts.read(response)
    return str(caught.value)


def test_a_refused_display_is_reported_with_the_hubs_reason() -> None:
    body = json.dumps({"detail": _REFUSAL, "code": "display_unavailable"}).encode()
    assert _failure(503, body) == f"Hub Display probe returned HTTP 503: {_REFUSAL}"


@pytest.mark.parametrize(
    "body",
    [b"", b"<html>", b"\xff", b"[]", b"{}", b'{"detail": [1]}', b'{"detail": " "}'],
)
def test_a_body_without_a_reason_leaves_the_status(body: bytes) -> None:
    assert _failure(500, body) == "Hub Display probe returned HTTP 500"


def test_a_reason_stays_one_bounded_line() -> None:
    shown = _failure(503, json.dumps({"detail": "a\nb" + "x" * 5000}).encode())
    assert "\n" not in shown
    assert len(shown) < 1100


def test_the_restart_timeout_names_the_hubs_reason() -> None:
    body = json.dumps({"detail": _REFUSAL, "code": "display_unavailable"}).encode()

    class _RefusingHub(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(503)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            """Keep the test output quiet."""

    with (
        HTTPServer(("127.0.0.1", 0), _RefusingHub) as hub,
        patch(
            "punt_lux.service._hub_http_exchange.HubPaths.read_port",
            return_value=hub.server_port,
        ),
    ):
        server = threading.Thread(target=hub.serve_forever, daemon=True)
        server.start()
        scope = DisplayRestartScope(
            RestartAttempt(DISPLAY_SPEC, 501, 0, 30, MagicMock()), MagicMock()
        )
        scope.connected(502, stabilizing=False)
        hub.shutdown()
        server.join(5)
    with pytest.raises(ReadinessError) as failure:
        scope.timeout(stabilizing=False)
    assert _REFUSAL in str(failure.value).split("\n")[0]
