"""A client kept across a Hub restart reaches the Hub on its new port."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from typing import TYPE_CHECKING

from punt_lux.client._rest_transport import _RestTransport
from punt_lux.client.rest_http_call import HttpCall
from punt_lux.kernel.hub_paths import HubPaths
from punt_lux.wire.model.client_identity import ClientIdentity

if TYPE_CHECKING:
    import pytest

_IDENTITY = ClientIdentity(kind="app", name="voxd", repo="/w/vox")


def _hub(answer: bytes) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Length", str(len(answer)))
            self.end_headers()
            self.wfile.write(answer)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    return server


def test_a_kept_client_follows_the_hub_to_its_new_port(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    old, new = _hub(b"old"), _hub(b"new")
    ports = [old.server_address[1]]

    def published(_paths: HubPaths) -> int:
        return ports[0]

    monkeypatch.setattr(HubPaths, "read_port", published)
    transport = _RestTransport.for_identity(_IDENTITY).http
    try:
        ports[0] = new.server_address[1]

        assert transport.request(HttpCall.read("/x", {})).body == b"new"
    finally:
        old.shutdown()
        new.shutdown()
