"""Tests for the Host and Origin guard on luxd's REST and WebSocket routes."""

from __future__ import annotations

import logging

import pytest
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
    "",
]
FOREIGN_ORIGINS = [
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
