"""LoopbackFailure names the party that failed, from the exception and luxd's link."""

from __future__ import annotations

import socket
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING

import pytest

from punt_lux.client.rest_loopback_failure import LoopbackFailure
from punt_lux.wire.operations.display_link import (
    ConnectedLinkState,
    DisconnectedLinkState,
)

if TYPE_CHECKING:
    from collections.abc import Generator

_DISCONNECTED = DisconnectedLinkState(
    linkage="held",
    live_scene_count=1,
    retry_delay_seconds=2.0,
    hub_host="h",
    hub_pid=1,
)
_CONNECTED = ConnectedLinkState(
    linkage="connected_active", live_scene_count=1, hub_host="h", hub_pid=1
)


@contextmanager
def _link_server(status: int, body: bytes) -> Generator[int]:
    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(status)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            """Silence the default stderr access log."""

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield int(server.server_address[1])
    finally:
        server.shutdown()
        server.server_close()


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def test_a_refused_connection_is_luxd_unreachable_without_asking_the_link() -> None:
    failure = LoopbackFailure(_free_port(), 0.5)
    message = str(failure.explain(ConnectionRefusedError("refused")))
    assert message.endswith("— refused")
    assert "not reachable" in message


def test_a_timeout_with_a_disconnected_link_names_the_display() -> None:
    with _link_server(200, _DISCONNECTED.model_dump_json().encode()) as port:
        message = str(LoopbackFailure(port, 0.5).explain(TimeoutError("timed out")))
    assert message == (
        f"luxd is running on port {port} but the Display is not answering — "
        "no reply within 0.5s"
    )


def test_a_timeout_with_a_connected_link_blames_neither() -> None:
    with _link_server(200, _CONNECTED.model_dump_json().encode()) as port:
        message = str(LoopbackFailure(port, 0.5).explain(TimeoutError("timed out")))
    assert message == (
        f"luxd is running on port {port} and reports its display link up, "
        "but this request did not answer within 0.5s"
    )


@pytest.mark.parametrize(
    ("status", "body"), [(500, b"{}"), (200, b"not json"), (200, b'{"kind": "x"}')]
)
def test_a_timeout_with_no_usable_link_is_luxd_unreachable(
    status: int, body: bytes
) -> None:
    with _link_server(status, body) as port:
        message = str(LoopbackFailure(port, 0.5).explain(TimeoutError("timed out")))
    assert message == f"luxd is not reachable on port {port} — timed out"


def test_a_timeout_with_luxd_down_is_luxd_unreachable() -> None:
    port = _free_port()
    message = str(LoopbackFailure(port, 0.5).explain(TimeoutError("timed out")))
    assert message == f"luxd is not reachable on port {port} — timed out"
