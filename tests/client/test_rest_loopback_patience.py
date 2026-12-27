"""A call may ask to be waited for longer than the client's own timeout."""

from __future__ import annotations

import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from typing import TYPE_CHECKING

import pytest

from punt_lux.client.rest_http_call import HttpCall
from punt_lux.client.rest_loopback import LoopbackTransport
from punt_lux.client.rest_transport import HubUnavailableError

if TYPE_CHECKING:
    from collections.abc import Iterator


class Slow(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        time.sleep(0.5)
        try:
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")
        except (BrokenPipeError, ConnectionResetError):
            # The short-timeout client closes before this delayed reply.
            return


@pytest.fixture
def port() -> Iterator[int]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), Slow)
    server.daemon_threads = False  # server_close joins the delayed replies.
    serving = Thread(target=server.serve_forever)
    serving.start()
    try:
        yield server.server_port
    finally:
        server.shutdown()
        serving.join()
        server.server_close()


def test_a_call_that_needs_longer_is_waited_for(port: int) -> None:
    call = HttpCall.read("/x", {}).waiting(5.0)

    assert LoopbackTransport(port, 0.1).request(call).status == 200


def test_any_other_call_keeps_the_clients_timeout(port: int) -> None:
    with pytest.raises(HubUnavailableError):
        LoopbackTransport(port, 0.1).request(HttpCall.read("/x", {}))
