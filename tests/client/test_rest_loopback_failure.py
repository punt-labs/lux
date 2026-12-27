"""LoopbackFailure names the party that failed, from the exception and luxd's link."""

from __future__ import annotations

import http.client
import socket
import threading
import time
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

LUX_LOG = "~" + "/.punt-labs/lux/logs/lux.log"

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


def test_a_timeout_with_an_http_error_link_names_the_status() -> None:
    with _link_server(500, b"{}") as port:
        message = str(LoopbackFailure(port, 0.5).explain(TimeoutError("timed out")))
    assert message == f"luxd answered /display/link on port {port} with HTTP 500"


@pytest.mark.parametrize("body", [b"not json", b'{"kind": "x"}'])
def test_a_timeout_with_an_unreadable_link_body_names_the_version_skew(
    body: bytes,
) -> None:
    with _link_server(200, body) as port:
        message = str(LoopbackFailure(port, 0.5).explain(TimeoutError("timed out")))
    assert message == (
        f"luxd answered /display/link on port {port} with a body this client "
        "cannot read; client and luxd versions may differ"
    )


def test_a_timeout_when_the_probe_also_times_out_says_luxd_is_stalled() -> None:
    release = threading.Event()

    class _Mute(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            release.wait(5.0)

        def log_message(self, format: str, *args: object) -> None:
            """Silence the default stderr access log."""

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Mute)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        port = int(server.server_address[1])
        message = str(LoopbackFailure(port, 0.5).explain(TimeoutError("timed out")))
    finally:
        release.set()
        server.shutdown()
        server.server_close()
    assert message == (
        f"luxd accepted the connection on port {port} but answered neither the "
        "request nor a status probe; luxd is stalled"
    )


def test_the_unreachable_message_carries_the_probes_own_error() -> None:
    port = _free_port()
    message = str(LoopbackFailure(port, 0.5).explain(TimeoutError("timed out")))
    assert message.startswith(f"luxd is not reachable on port {port} — ")
    assert "Connection refused" in message  # the probe's, not the request's
    assert "timed out" not in message


def test_a_probe_connect_that_times_out_says_luxd_is_stalled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def hang(self: http.client.HTTPConnection) -> None:
        raise TimeoutError("timed out")

    monkeypatch.setattr(http.client.HTTPConnection, "connect", hang)
    message = str(LoopbackFailure(_free_port(), 0.5).explain(TimeoutError("t")))
    assert message.endswith("luxd is stalled")
    assert "did not accept a connection" in message


@pytest.mark.parametrize(
    "exc",
    [http.client.BadStatusLine("garbage"), http.client.IncompleteRead(b"x", 5)],
)
def test_a_request_luxd_answered_with_malformed_http_is_not_unreachable(
    exc: Exception,
) -> None:
    message = str(LoopbackFailure(_free_port(), 0.5).explain(exc))
    assert "sent a malformed reply" in message
    assert "not reachable" not in message


def test_a_broken_pipe_after_the_server_accepted_is_a_dropped_request() -> None:
    message = str(LoopbackFailure(_free_port(), 0.5).explain(BrokenPipeError("pipe")))
    assert message.endswith("closed the connection without replying; see " + LUX_LOG)


def test_a_probe_answered_with_garbage_is_a_malformed_reply() -> None:
    class _Garbage(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.wfile.write(b"NOT HTTP AT ALL\r\n\r\n")

        def log_message(self, format: str, *args: object) -> None:
            """Silence the default stderr access log."""

        def send_response(self, *args: object, **kwargs: object) -> None:
            """Send nothing of the usual status line."""

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Garbage)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        port = int(server.server_address[1])
        message = str(LoopbackFailure(port, 0.5).explain(TimeoutError("timed out")))
    finally:
        server.shutdown()
        server.server_close()
    assert f"luxd on port {port} sent a malformed reply" in message


@pytest.mark.parametrize(
    "exc", [http.client.RemoteDisconnected("closed"), ConnectionResetError("reset")]
)
def test_a_request_luxd_dropped_points_at_the_log(exc: Exception) -> None:
    message = str(LoopbackFailure(_free_port(), 0.5).explain(exc))
    assert message.endswith("closed the connection without replying; see " + LUX_LOG)
    assert "not reachable" not in message


def _spy_probe_timeouts(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    seen: list[float] = []
    real = http.client.HTTPConnection

    def spy(host: str, port: int, timeout: float) -> http.client.HTTPConnection:
        seen.append(timeout)
        return real(host, port, timeout=timeout)

    monkeypatch.setattr(
        "punt_lux.client.rest_loopback_failure.http.client.HTTPConnection", spy
    )
    return seen


def test_the_status_probe_is_bounded_shorter_than_a_long_request_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen = _spy_probe_timeouts(monkeypatch)
    LoopbackFailure(_free_port(), 2.0).explain(TimeoutError("timed out"))
    assert seen == [0.5]


def test_the_probe_never_outlasts_a_request_timeout_shorter_than_its_bound(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen = _spy_probe_timeouts(monkeypatch)
    LoopbackFailure(_free_port(), 0.2).explain(TimeoutError("timed out"))
    assert seen == [0.2]


def test_a_probe_reply_that_dribbles_past_the_bound_is_cut_off_as_a_whole() -> None:
    """Each socket wait is under 0.5 s, but the probe as a whole must stay within it."""

    class _Dribble(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            body = _CONNECTED.model_dump_json().encode()
            try:
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.flush()
                time.sleep(0.35)  # each wait is short...
                self.wfile.write(body[:5])
                self.wfile.flush()
                time.sleep(0.35)  # ...but the whole reply takes 0.7 s
                self.wfile.write(body[5:])
            except (BrokenPipeError, ConnectionResetError):
                # The bounded probe can close while the server is asleep.
                return

        def log_message(self, format: str, *args: object) -> None:
            """Silence the default stderr access log."""

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Dribble)
    server.daemon_threads = False  # Join the last write after measuring the probe.
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        port = int(server.server_address[1])
        started = time.monotonic()
        message = str(LoopbackFailure(port, 2.0).explain(TimeoutError("timed out")))
        elapsed = time.monotonic() - started
    finally:
        server.shutdown()
        server.server_close()
    assert message.endswith("luxd is stalled")
    assert elapsed < 0.65  # the 0.5 s bound, not the 0.7 s the reply took
