"""Tests for the Host and Origin guard on luxd's REST and WebSocket routes."""

from __future__ import annotations

import logging
import socket
import threading
import time
from typing import TYPE_CHECKING

import pytest
import uvicorn
from fastapi import FastAPI, WebSocket
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from punt_lux.hub.loopback_guard import LoopbackGuard
from punt_lux.hub.luxd import build_app
from punt_lux.hub.transport_policy import LoopbackTransportPolicy

if TYPE_CHECKING:
    from starlette.types import Message, Receive, Scope, Send

_LOOPBACK = {"host": "127.0.0.1:8430"}
_APP_HEADERS = {
    **_LOOPBACK,
    "X-Lux-Client-Kind": "app",
    "X-Lux-Client-Name": "guardtest",
    "X-Lux-Client-Host": "test-host",
    "X-Lux-Client-Repo": "/w/guardtest",
}
LOOPBACK_HOSTS = [
    "127.0.0.1",
    "127.0.0.1:8430",
    "localhost",
    "localhost:8430",
    "LOCALHOST:8430",
    "[::1]",
    "[::1]:8430",
]
LOOPBACK_ORIGINS = [
    "http://127.0.0.1",
    "http://127.0.0.1:8430",
    "http://localhost:3000",
    "https://localhost",
    "http://[::1]:8430",
]
FOREIGN_HOSTS = [
    "evil.example",
    "evil.example:8430",
    "127.0.0.1.evil.example:8430",
    "localhost.evil.example",
    "10.0.0.5:8430",
    "127.0.0.1:8430@evil",
    "127.0.0.1:evil",
    "localhost:8430, evil.com",
    "[::1]evil.com:80",
    "::1",
    "127.0.0.1\t",
    "[::1]evil.example:8430",
    "[::1",
    "localhost:notaport",
    "127.0.0.1:",
    "localhost:0",
    "localhost:65536",
    "[::1]:",
    "",
]
FOREIGN_ORIGINS = [
    "http://u@localhost",
    "http://user:pw@127.0.0.1:8430",
    "http://localhost/",
    "http://localhost/path",
    "http://localhost?q=1",
    "http://localhost#frag",
    "http://localhost:notaport",
    "http://localhost:99999",
    "http://localhost:",
    "ftp://localhost",
    "localhost",
    "http://evil.example",
    "https://evil.example:8430",
    "http://localhost.evil.example",
    "null",
    "file://",
]


def _guarded_app() -> FastAPI:
    app = FastAPI()

    @app.get("/ping")
    async def _ping() -> dict[str, str]:
        return {"ok": "yes"}

    @app.websocket("/ws")
    async def _ws(ws: WebSocket) -> None:
        await ws.accept()
        await ws.send_text("hello")
        await ws.close()

    app.add_middleware(LoopbackGuard, policy=LoopbackTransportPolicy())
    return app


class TestPolicyHostAndOrigin:
    @pytest.mark.parametrize("value", LOOPBACK_HOSTS)
    def test_loopback_host_header_is_allowed(self, value: str) -> None:
        assert LoopbackTransportPolicy().allows_host_header(value) is True

    @pytest.mark.parametrize("value", FOREIGN_HOSTS)
    def test_foreign_host_header_is_refused(self, value: str) -> None:
        assert LoopbackTransportPolicy().allows_host_header(value) is False

    @pytest.mark.parametrize("value", LOOPBACK_ORIGINS)
    def test_loopback_origin_is_allowed(self, value: str) -> None:
        assert LoopbackTransportPolicy().allows_origin_header(value) is True

    @pytest.mark.parametrize("value", FOREIGN_ORIGINS)
    def test_foreign_origin_is_refused(self, value: str) -> None:
        assert LoopbackTransportPolicy().allows_origin_header(value) is False


class TestRestOrigin:
    """A cross-site Origin is refused on any HTTP request, not only on /ws."""

    def test_cross_site_post_with_loopback_host_is_forbidden(self) -> None:
        app = _guarded_app()

        @app.post("/open")
        async def _open() -> dict[str, str]:
            return {"ok": "yes"}

        resp = TestClient(app, base_url="http://127.0.0.1:8430").post(
            "/open", headers={"origin": "http://evil.example"}
        )
        assert resp.status_code == 403

    @pytest.mark.parametrize("origin", [None, *LOOPBACK_ORIGINS])
    def test_no_origin_or_loopback_origin_passes(self, origin: str | None) -> None:
        headers = {} if origin is None else {"origin": origin}
        client = TestClient(_guarded_app(), base_url="http://127.0.0.1:8430")
        assert client.get("/ping", headers=headers).status_code == 200

    def test_repeated_origin_on_http_is_forbidden(self) -> None:
        client = TestClient(_guarded_app(), base_url="http://127.0.0.1:8430")
        resp = client.get(
            "/ping",
            headers=[("origin", "http://evil.example"), ("origin", "http://localhost")],
        )
        assert resp.status_code == 403


class TestRestHost:
    @pytest.mark.parametrize("host", LOOPBACK_HOSTS)
    def test_loopback_host_reaches_the_route(self, host: str) -> None:
        resp = TestClient(_guarded_app(), base_url="http://127.0.0.1:8430").get(
            "/ping", headers={"host": host}
        )
        assert resp.status_code == 200

    @pytest.mark.parametrize("host", [h for h in FOREIGN_HOSTS if h])
    def test_foreign_host_is_refused(self, host: str) -> None:
        resp = TestClient(_guarded_app(), base_url="http://127.0.0.1:8430").get(
            "/ping", headers={"host": host}
        )
        assert resp.status_code == 421

    def test_refusal_logs_the_offending_host_at_warning(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING):
            TestClient(_guarded_app(), base_url="http://127.0.0.1:8430").get(
                "/ping", headers={"host": "evil.example"}
            )
        assert any(
            r.levelno == logging.WARNING and "evil.example" in r.getMessage()
            for r in caplog.records
        )


class TestWebSocketOrigin:
    def test_upgrade_without_origin_is_accepted(self) -> None:
        with TestClient(
            _guarded_app(), base_url="http://127.0.0.1:8430"
        ).websocket_connect("/ws", headers=_LOOPBACK) as ws:
            assert ws.receive_text() == "hello"

    @pytest.mark.parametrize("origin", LOOPBACK_ORIGINS)
    def test_loopback_origin_is_accepted(self, origin: str) -> None:
        client = TestClient(_guarded_app(), base_url="http://127.0.0.1:8430")
        with client.websocket_connect(
            "/ws", headers={**_LOOPBACK, "origin": origin}
        ) as ws:
            assert ws.receive_text() == "hello"

    @pytest.mark.parametrize("origin", FOREIGN_ORIGINS)
    def test_foreign_origin_is_refused(self, origin: str) -> None:
        client = TestClient(_guarded_app(), base_url="http://127.0.0.1:8430")
        with (
            pytest.raises(WebSocketDisconnect),
            client.websocket_connect("/ws", headers={**_LOOPBACK, "origin": origin}),
        ):
            pass

    def test_foreign_host_upgrade_is_refused(self) -> None:
        client = TestClient(_guarded_app(), base_url="http://127.0.0.1:8430")
        with (
            pytest.raises(WebSocketDisconnect),
            client.websocket_connect("/ws", headers={"host": "evil.example"}),
        ):
            pass

    def test_refusal_logs_the_offending_origin_at_warning(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        client = TestClient(_guarded_app(), base_url="http://127.0.0.1:8430")
        with (
            caplog.at_level(logging.WARNING),
            pytest.raises(WebSocketDisconnect),
            client.websocket_connect(
                "/ws", headers={**_LOOPBACK, "origin": "http://evil.example"}
            ),
        ):
            pass
        assert any(
            r.levelno == logging.WARNING and "non-loopback Origin" in r.getMessage()
            for r in caplog.records
        )


class TestBuildAppIsGuarded:
    """Drive the real luxd app: REST on /scenes and the /ws upgrade."""

    def test_rest_route_refuses_a_foreign_host(self) -> None:
        with TestClient(build_app(), base_url="http://evil.example:8430") as client:
            assert client.get("/scenes").status_code == 421

    def test_rest_route_accepts_a_loopback_host(self) -> None:
        with TestClient(build_app(), base_url="http://127.0.0.1:8430") as client:
            assert client.get("/health").status_code == 200
            response = client.get("/scenes")
            assert response.status_code == 409
            assert response.json()["code"] == "rejected"

    def test_ws_refuses_a_foreign_origin(self) -> None:
        client = TestClient(build_app(), base_url="http://127.0.0.1:8430")
        with (
            pytest.raises(WebSocketDisconnect) as refused,
            client.websocket_connect(
                "/ws", headers={**_APP_HEADERS, "origin": "http://evil.example"}
            ),
        ):
            pass
        assert refused.value.code == 1008

    @pytest.mark.parametrize("origin", [None, "http://localhost:3000"])
    def test_ws_with_loopback_host_and_origin_completes_the_handshake(
        self, origin: str | None
    ) -> None:
        client = TestClient(build_app(), base_url="http://127.0.0.1:8430")
        headers = _APP_HEADERS if origin is None else {**_APP_HEADERS, "origin": origin}
        with client.websocket_connect("/ws", headers=headers) as ws:
            assert ws.receive_json()


def _scope(kind: str, headers: list[tuple[bytes, bytes]], path: str = "/ping") -> Scope:
    return {"type": kind, "path": path, "headers": headers}


async def _drive(guard: LoopbackGuard, scope: Scope) -> list[Message]:
    sent: list[Message] = []

    async def _receive() -> Message:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def _send(message: Message) -> None:
        sent.append(message)

    await guard(scope, _receive, _send)
    return sent


async def _reached(_scope: Scope, _receive: Receive, send: Send) -> None:
    await send({"type": "http.response.start", "status": 204, "headers": []})


_HOST_PAIRS = [
    (b"127.0.0.1:8430", b"evil.example"),
    (b"evil.example", b"127.0.0.1:8430"),
    (b"localhost:8430", b"127.0.0.1:8430"),
]
_ORIGIN_PAIRS = [
    (b"http://localhost", b"http://evil.example"),
    (b"http://evil.example", b"http://localhost"),
    (b"http://localhost", b"http://127.0.0.1"),
]


class TestRepeatedHeaders:
    """Any second copy is refused, whichever copy is loopback and whatever order."""

    @pytest.mark.anyio
    @pytest.mark.parametrize(("first", "second"), _HOST_PAIRS)
    async def test_repeated_host_is_refused_on_http(
        self, first: bytes, second: bytes
    ) -> None:
        guard = LoopbackGuard(_reached, LoopbackTransportPolicy())
        headers = [(b"host", first), (b"host", second)]
        sent = await _drive(guard, _scope("http", headers))
        assert sent[0]["status"] == 421

    @pytest.mark.anyio
    @pytest.mark.parametrize(("first", "second"), _HOST_PAIRS)
    async def test_repeated_host_is_refused_on_ws(
        self, first: bytes, second: bytes
    ) -> None:
        guard = LoopbackGuard(_reached, LoopbackTransportPolicy())
        headers = [(b"host", first), (b"host", second)]
        sent = await _drive(guard, _scope("websocket", headers))
        assert sent == [{"type": "websocket.close", "code": 1008}]

    @pytest.mark.anyio
    @pytest.mark.parametrize(("first", "second"), _ORIGIN_PAIRS)
    async def test_repeated_origin_is_refused_on_http(
        self, first: bytes, second: bytes
    ) -> None:
        guard = LoopbackGuard(_reached, LoopbackTransportPolicy())
        headers = [
            (b"host", b"127.0.0.1:8430"),
            (b"origin", first),
            (b"origin", second),
        ]
        sent = await _drive(guard, _scope("http", headers))
        assert sent[0]["status"] == 403

    @pytest.mark.anyio
    @pytest.mark.parametrize(("first", "second"), _ORIGIN_PAIRS)
    async def test_repeated_origin_is_refused_on_ws(
        self, first: bytes, second: bytes
    ) -> None:
        guard = LoopbackGuard(_reached, LoopbackTransportPolicy())
        headers = [
            (b"host", b"127.0.0.1:8430"),
            (b"origin", first),
            (b"origin", second),
        ]
        sent = await _drive(guard, _scope("websocket", headers))
        assert sent == [{"type": "websocket.close", "code": 1008}]

    @pytest.mark.anyio
    async def test_single_loopback_headers_pass(self) -> None:
        guard = LoopbackGuard(_reached, LoopbackTransportPolicy())
        sent = await _drive(guard, _scope("http", [(b"host", b"localhost:8430")]))
        assert sent[0]["status"] == 204


class TestRefusalLogging:
    def test_long_value_is_truncated_and_path_is_logged(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING):
            TestClient(_guarded_app()).get("/ping", headers={"host": "e" * 16000})
        (record,) = [r for r in caplog.records if r.name.endswith("loopback_guard")]
        assert len(record.getMessage()) < 400
        assert "/ping" in record.getMessage()

    def test_burst_of_identical_refusals_writes_one_line(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        client = TestClient(_guarded_app())
        with caplog.at_level(logging.WARNING):
            for _ in range(25):
                client.get("/ping", headers={"host": "evil.example"})
        lines = [r for r in caplog.records if r.name.endswith("loopback_guard")]
        assert len(lines) == 1

    @pytest.mark.anyio
    async def test_repeated_loopback_hosts_are_logged_as_repeated(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        guard = LoopbackGuard(_reached, LoopbackTransportPolicy())
        headers = [(b"host", b"localhost:8430"), (b"host", b"127.0.0.1:8430")]
        with caplog.at_level(logging.WARNING):
            await _drive(guard, _scope("http", headers))
        (record,) = [r for r in caplog.records if r.name.endswith("loopback_guard")]
        assert "repeated Host" in record.getMessage()
        assert "non-loopback" not in record.getMessage()

    @pytest.mark.anyio
    async def test_missing_host_is_logged_as_missing(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        guard = LoopbackGuard(_reached, LoopbackTransportPolicy())
        with caplog.at_level(logging.WARNING):
            sent = await _drive(guard, _scope("http", []))
        assert sent[0]["status"] == 421
        (record,) = [r for r in caplog.records if r.name.endswith("loopback_guard")]
        assert "missing Host" in record.getMessage()

    @pytest.mark.anyio
    async def test_repeated_origin_is_logged_as_repeated(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        guard = LoopbackGuard(_reached, LoopbackTransportPolicy())
        headers = [
            (b"host", b"127.0.0.1:8430"),
            (b"origin", b"http://localhost"),
            (b"origin", b"http://127.0.0.1"),
        ]
        with caplog.at_level(logging.WARNING):
            await _drive(guard, _scope("http", headers))
        (record,) = [r for r in caplog.records if r.name.endswith("loopback_guard")]
        assert "repeated Origin" in record.getMessage()

    def test_distinct_values_each_log_once(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        client = TestClient(_guarded_app())
        with caplog.at_level(logging.WARNING):
            for host in ("a.example", "b.example", "a.example"):
                client.get("/ping", headers={"host": host})
        lines = [r for r in caplog.records if r.name.endswith("loopback_guard")]
        assert len(lines) == 2


class TestWhatARealClientSees:
    """Through uvicorn, a /ws refusal is an HTTP 403 handshake denial."""

    @staticmethod
    def _upgrade_status(port: int, headers: dict[str, str]) -> str:
        lines = [
            "GET /ws HTTP/1.1",
            *(f"{k}: {v}" for k, v in headers.items()),
            "Connection: Upgrade",
            "Upgrade: websocket",
            "Sec-WebSocket-Version: 13",
            "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==",
            "",
            "",
        ]
        with socket.create_connection(("127.0.0.1", port), timeout=5) as conn:
            conn.sendall("\r\n".join(lines).encode())
            received = b""
            while b"\r\n" not in received:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                received += chunk
            return received.decode("latin-1").split("\r\n", 1)[0]

    @pytest.fixture
    def port(self):
        config = uvicorn.Config(
            _guarded_app(), host="127.0.0.1", port=0, log_level="warning"
        )
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and time.monotonic() < deadline:
                time.sleep(0.02)
            assert server.started
            yield server.servers[0].sockets[0].getsockname()[1]
        finally:
            server.should_exit = True
            thread.join(timeout=10)

    def test_foreign_origin_gets_http_403(self, port: int) -> None:
        headers = {"Host": f"127.0.0.1:{port}", "Origin": "http://evil.example"}
        assert self._upgrade_status(port, headers).split()[1] == "403"

    def test_foreign_host_gets_http_403(self, port: int) -> None:
        assert self._upgrade_status(port, {"Host": "evil.example"}).split()[1] == "403"

    def test_loopback_upgrade_switches_protocols(self, port: int) -> None:
        headers = {"Host": f"127.0.0.1:{port}"}
        assert self._upgrade_status(port, headers).split()[1] == "101"


class TestLogInjection:
    @pytest.mark.anyio
    async def test_decoded_newline_in_path_cannot_forge_a_log_line(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        guard = LoopbackGuard(_reached, LoopbackTransportPolicy())
        scope = _scope(
            "http", [(b"host", b"evil.example")], path="/a\nWARNING forged line"
        )
        with caplog.at_level(logging.WARNING):
            await _drive(guard, scope)
        (record,) = [r for r in caplog.records if r.name.endswith("loopback_guard")]
        assert "\n" not in record.getMessage()
        assert "\\n" in record.getMessage()
