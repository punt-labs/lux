"""Tests for the Host and Origin guard on luxd's REST and WebSocket routes."""

from __future__ import annotations

import logging
import socket
import threading
import time

import pytest
import uvicorn
from fastapi import FastAPI, WebSocket
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from punt_lux.hub.loopback_guard import LoopbackGuard
from punt_lux.hub.luxd import build_app
from punt_lux.hub.transport_policy import LoopbackTransportPolicy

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
            r.levelno == logging.WARNING and "http://evil.example" in r.getMessage()
            for r in caplog.records
        )


class TestBuildAppIsGuarded:
    """Drive the real luxd app: REST on /scenes and the /ws upgrade."""

    def test_rest_route_refuses_a_foreign_host(self) -> None:
        with TestClient(build_app(), base_url="http://evil.example:8430") as client:
            assert client.get("/scenes").status_code == 421

    def test_rest_route_accepts_a_loopback_host(self) -> None:
        with TestClient(build_app(), base_url="http://127.0.0.1:8430") as client:
            assert client.get("/scenes").status_code == 200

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


def _scope(kind: str, headers: list[tuple[bytes, bytes]], path: str = "/ping") -> dict:
    return {"type": kind, "path": path, "headers": headers}


async def _drive(guard: LoopbackGuard, scope: dict) -> list[dict]:
    sent: list[dict] = []

    async def _receive() -> dict:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def _send(message: dict) -> None:
        sent.append(message)

    await guard(scope, _receive, _send)
    return sent


async def _reached(_scope: dict, _receive: object, send: object) -> None:
    await send({"type": "http.response.start", "status": 204, "headers": []})  # type: ignore[operator]


class TestRepeatedHeaders:
    @pytest.mark.anyio
    async def test_second_origin_on_ws_is_refused(self) -> None:
        guard = LoopbackGuard(_reached, LoopbackTransportPolicy())
        headers = [
            (b"host", b"127.0.0.1:8430"),
            (b"origin", b"http://evil.example"),
            (b"origin", b"http://localhost"),
        ]
        sent = await _drive(guard, _scope("websocket", headers))
        assert sent == [{"type": "websocket.close", "code": 1008}]

    @pytest.mark.anyio
    async def test_second_host_is_refused(self) -> None:
        guard = LoopbackGuard(_reached, LoopbackTransportPolicy())
        headers = [(b"host", b"evil.example"), (b"host", b"127.0.0.1:8430")]
        sent = await _drive(guard, _scope("http", headers))
        assert sent[0]["status"] == 421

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
            return conn.recv(4096).decode("latin-1").split("\r\n", 1)[0]

    @pytest.fixture
    def port(self):
        config = uvicorn.Config(
            _guarded_app(), host="127.0.0.1", port=0, log_level="warning"
        )
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        deadline = time.monotonic() + 10
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.02)
        assert server.started
        yield server.servers[0].sockets[0].getsockname()[1]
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
