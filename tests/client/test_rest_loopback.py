"""The production loopback transport — over real sockets, no luxd process.

A refused connection must surface as ``HubUnavailableError`` rather than a raw
``OSError``; a reachable server's reply must come back as an ``HttpResponse``
with the body read and the connection closed.
"""

from __future__ import annotations

import socket
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
from typing import TYPE_CHECKING

import pytest

from punt_lux.client.rest_http_call import HttpCall
from punt_lux.client.rest_loopback import LoopbackTransport
from punt_lux.client.rest_transport import HubUnavailableError
from punt_lux.wire.operations.display_link import (
    ConnectedLinkState,
    DisconnectedLinkState,
)

if TYPE_CHECKING:
    from collections.abc import Generator


@contextmanager
def _bound_unlistened_port() -> Generator[int]:
    """Bind :0 without listening and hold it for the caller's scope.

    A bound socket that never calls ``listen`` has no accept queue, so the
    kernel refuses inbound connections with ECONNREFUSED. Holding it open keeps
    the port from being reused mid-test, which is what makes the refusal
    deterministic — releasing it (the old shape) freed the port to be reassigned
    and answered by something else.
    """
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        probe.bind(("127.0.0.1", 0))
        yield int(probe.getsockname()[1])
    finally:
        probe.close()


def test_loopback_transport_wraps_a_refused_connection() -> None:
    # A bound-but-unlistened port refuses the connection; the transport reports
    # luxd unreachable rather than leaking the OSError.
    with _bound_unlistened_port() as port:
        transport = LoopbackTransport(port, timeout=1.0)
        with pytest.raises(
            HubUnavailableError, match=r"not reachable|did not accept"
        ) as failure:
            transport.request(HttpCall.read("/display/ping", {}))
        assert isinstance(failure.value, ConnectionError)


def test_loopback_transport_sends_json_and_reads_the_reply() -> None:
    captured: dict[str, object] = {}

    class _Handler(BaseHTTPRequestHandler):
        def do_PUT(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            captured["path"] = self.path
            captured["content_type"] = self.headers.get("Content-Type")
            captured["client_name"] = self.headers.get("X-Lux-Client-Name")
            captured["body"] = self.rfile.read(length)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"kind":"ok","scene_id":"s1"}')

        def log_message(self, format: str, *args: object) -> None:
            """Silence the default stderr access log."""

    server = HTTPServer(("127.0.0.1", 0), _Handler)
    worker = threading.Thread(target=server.handle_request)
    worker.start()
    try:
        transport = LoopbackTransport(server.server_address[1], timeout=2.0)
        call = HttpCall(
            "PUT", "/scenes/s1", b'{"scene_id":"s1"}', {"X-Lux-Client-Name": "cli-tool"}
        )
        response = transport.request(call)
    finally:
        worker.join(timeout=2.0)
        server.server_close()
    # The reply was read back, and the connection carried a JSON content-type, the
    # exact path, and the caller's identity header. The request returned (the
    # finally-close ran) without leak.
    assert response.status == 200
    assert response.body == b'{"kind":"ok","scene_id":"s1"}'
    assert captured["path"] == "/scenes/s1"
    assert captured["content_type"] == "application/json"
    assert captured["client_name"] == "cli-tool"
    assert captured["body"] == b'{"scene_id":"s1"}'


_DISCONNECTED = DisconnectedLinkState(
    linkage="disconnected",
    live_scene_count=0,
    retry_delay_seconds=2.0,
    hub_host="h",
    hub_pid=1,
)
_CONNECTED = ConnectedLinkState(
    linkage="connected_idle", live_scene_count=0, hub_host="h", hub_pid=1
)


class _SlowDisplayHub(BaseHTTPRequestHandler):
    """A Hub whose Display-bound routes never answer while its own routes do."""

    release: threading.Event
    link_body: bytes

    def do_GET(self) -> None:
        if self.path == "/display/link":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(self.link_body)
            return
        self.release.wait(5.0)  # the request is stuck somewhere behind the Hub

    def log_message(self, format: str, *args: object) -> None:
        """Silence the default stderr access log."""


def _slow_hub(
    link: ConnectedLinkState | DisconnectedLinkState,
) -> type[_SlowDisplayHub]:
    return type(
        "Handler",
        (_SlowDisplayHub,),
        {
            "release": threading.Event(),
            "link_body": link.model_dump_json().encode(),
        },
    )


@contextmanager
def _hub(handler: type[BaseHTTPRequestHandler]) -> Generator[int]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    server.daemon_threads = True
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        yield int(server.server_address[1])
    finally:
        server.shutdown()
        server.server_close()


def test_a_timeout_names_the_display_when_the_hub_says_it_is_not_connected() -> None:
    handler = _slow_hub(_DISCONNECTED)
    with _hub(handler) as port:
        transport = LoopbackTransport(port, timeout=0.5)
        try:
            with pytest.raises(HubUnavailableError) as failure:
                transport.request(HttpCall.read("/display/ping", {}))
        finally:
            handler.release.set()
    message = str(failure.value)
    assert "Display is not answering" in message
    assert "not reachable" not in message


def test_a_timeout_does_not_blame_the_display_when_the_hub_says_it_is_connected() -> (
    None
):
    handler = _slow_hub(_CONNECTED)
    with _hub(handler) as port:
        transport = LoopbackTransport(port, timeout=0.5)
        try:
            with pytest.raises(HubUnavailableError) as failure:
                transport.request(HttpCall.read("/display/ping", {}))
        finally:
            handler.release.set()
    message = str(failure.value)
    assert "Display" not in message
    assert "not reachable" not in message
    assert "did not answer" in message


def test_a_hub_that_accepts_but_answers_nothing_is_reported_stalled() -> None:
    # Not even the Hub's own route answers: luxd itself is the stalled party.
    class _Mute(BaseHTTPRequestHandler):
        release = threading.Event()

        def do_GET(self) -> None:
            self.release.wait(5.0)

        def log_message(self, format: str, *args: object) -> None:
            """Silence the default stderr access log."""

    with _hub(_Mute) as port:
        transport = LoopbackTransport(port, timeout=0.5)
        try:
            with pytest.raises(HubUnavailableError, match="luxd is stalled"):
                transport.request(HttpCall.read("/display/ping", {}))
        finally:
            _Mute.release.set()
