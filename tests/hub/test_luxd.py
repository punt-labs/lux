"""Tests for punt_lux.hub.luxd -- the streamable-HTTP session hub entry point."""

from __future__ import annotations

import logging
import sys
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

import anyio
import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.luxd import build_app, main, serve
from punt_lux.hub.mcp_transport import McpHttpTransport
from punt_lux.hub.start_settings import StartSettings

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from punt_lux.wire.model.ids import SceneId


class TestHealthRoute:
    def test_returns_ok_with_zero_sessions(self):
        client = TestClient(build_app(), base_url="http://127.0.0.1:8430")
        resp = client.get("/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert data["sessions"] == 0
        assert "display" not in data


def _mcp_without_the_guard() -> FastAPI:
    """Return an app serving only /mcp, so the SDK's own checks are tested alone."""
    transport = McpHttpTransport()

    @asynccontextmanager
    async def _lifespan(_app: FastAPI) -> AsyncGenerator[None]:
        async with transport.lifespan():
            yield

    app = FastAPI(lifespan=_lifespan)
    transport.mount(app)
    return app


class TestMcpRoute:
    def test_the_sdk_rejects_a_cross_site_origin_without_the_guard(self):
        """The SDK's own Origin check holds with the loopback guard absent."""
        app = _mcp_without_the_guard()
        with TestClient(app, base_url="http://127.0.0.1:8430") as client:
            resp = client.post(
                "/mcp?session_key=xsite",
                headers={
                    "content-type": "application/json",
                    "accept": "application/json, text/event-stream",
                    "host": "127.0.0.1:8430",
                    "origin": "http://evil.com",
                },
                json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
            )
        assert resp.status_code == 403

    def test_the_sdk_rejects_a_foreign_host_without_the_guard(self):
        """The SDK's own DNS-rebinding check holds with the loopback guard absent."""
        app = _mcp_without_the_guard()
        with TestClient(app, base_url="http://127.0.0.1:8430") as client:
            resp = client.post(
                "/mcp?session_key=foreign",
                headers={
                    "content-type": "application/json",
                    "host": "evil.example:9",
                },
                json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
            )
        assert resp.status_code == 421

    def test_the_assembled_app_rejects_a_foreign_host_on_mcp(self):
        """The assembled app refuses a non-loopback Host on /mcp (421)."""
        with TestClient(build_app(), base_url="http://127.0.0.1:8430") as client:
            resp = client.post(
                "/mcp?session_key=foreign",
                headers={
                    "content-type": "application/json",
                    "host": "evil.example:9",
                },
                json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
            )
        assert resp.status_code == 421

    def test_accepts_loopback_host(self):
        """A loopback Host passes the DNS-rebinding guard — the positive case.

        The negative (foreign Host -> 421) is meaningless without proving the
        guard admits the host luxd actually binds. A loopback Host is not
        rejected as a rebinding attempt; the request reaches the MCP layer.
        """
        with TestClient(build_app(), base_url="http://127.0.0.1:8430") as client:
            resp = client.post(
                "/mcp?session_key=loopback",
                headers={
                    "content-type": "application/json",
                    "accept": "application/json, text/event-stream",
                    "host": "127.0.0.1:8430",
                },
                json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
            )
        assert resp.status_code != 421
        assert resp.status_code != 403

    def test_rejects_cross_site_origin(self):
        """The assembled app refuses a loopback Host with a foreign Origin (403).

        A browser page on another origin can send a loopback Host, so a passing
        Host check is not enough. The SDK's own Origin check is tested alone in
        ``test_the_sdk_rejects_a_cross_site_origin_without_the_guard``.
        """
        with TestClient(build_app(), base_url="http://127.0.0.1:8430") as client:
            resp = client.post(
                "/mcp?session_key=xsite",
                headers={
                    "content-type": "application/json",
                    "accept": "application/json, text/event-stream",
                    "host": "127.0.0.1:8430",
                    "origin": "http://evil.com",
                },
                json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
            )
        assert resp.status_code == 403


class TestBuildApp:
    def test_returns_fastapi_app(self):
        assert isinstance(build_app(), FastAPI)

    def test_has_health_and_mcp_routes(self):
        app = build_app()
        paths = [getattr(r, "path", None) for r in app.routes]
        assert "/health" in paths
        assert "/mcp" in paths


class TestLifespanOrdering:
    def test_caller_lifespan_wraps_transport_lifespan(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The caller lifespan is outermost, so on shutdown the transport
        (session drain + cleanup) unwinds before the caller's writer stops —
        otherwise cleanup's display effects would land on a dead replicator."""
        order: list[str] = []

        @asynccontextmanager
        async def _transport_lifespan(self: McpHttpTransport) -> AsyncGenerator[None]:
            order.append("transport-enter")
            try:
                yield
            finally:
                order.append("transport-exit")

        monkeypatch.setattr(McpHttpTransport, "lifespan", _transport_lifespan)

        @asynccontextmanager
        async def _caller(app: FastAPI) -> AsyncGenerator[None]:
            order.append("caller-enter")
            try:
                yield
            finally:
                order.append("caller-exit")

        app = build_app(lifespan=_caller)

        async def _cycle() -> None:
            async with app.router.lifespan_context(app):
                pass

        anyio.run(_cycle)

        assert order == [
            "caller-enter",
            "transport-enter",
            "transport-exit",
            "caller-exit",
        ]


class TestStartupBindGuard:
    def test_refuses_non_loopback_host_at_startup(self):
        """serve() refuses an off-loopback bind before it ever binds a socket."""
        with pytest.raises(SystemExit) as exc:
            serve(host="192.0.2.1")
        assert exc.value.code == 2

    def test_refuses_the_ipv6_loopback_at_startup(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Clients dial 127.0.0.1, so an IPv6-only bind would be unreachable."""
        with caplog.at_level(logging.WARNING), pytest.raises(SystemExit) as exc:
            serve(host="::1")
        assert exc.value.code == 2
        message = caplog.records[-1].getMessage()
        assert "'::1'" in message
        assert "non-loopback" not in message
        assert "127.0.0.1" in message


def test_main_rejects_partial_display_tls_settings(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in ("HOST", "PORT", "CA", "CERT", "KEY"):
        monkeypatch.delenv(f"LUX_DISPLAY_TLS_{name}", raising=False)
    monkeypatch.setattr(sys, "argv", ["luxd-hub", "--display-tls-host", "localhost"])

    with pytest.raises(SystemExit) as error:
        main()

    assert error.value.code == 2
    assert (
        "Display TLS requires host, port, CA, certificate and key"
        in capsys.readouterr().err
    )


class TestGracefulShutdownBound:
    """Bound uvicorn shutdown while connections are still open.

    Unset, ``timeout_graceful_shutdown`` defaults to ``None`` -- uvicorn
    waits indefinitely for every open connection to close before a
    SIGTERM-triggered shutdown completes. luxd serves long-lived MCP
    streamable-HTTP sessions by design, so an unbounded window means a
    healthy, in-use luxd never exits on its own supervisor-issued restart
    or bootout. This is a spot check on the ``uvicorn.Config`` value, not a
    live shutdown -- the live-shutdown behavior is exercised by hand
    against a real process, not reproducible cheaply in the unit tier.
    """

    def test_serve_configures_a_bounded_graceful_shutdown(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        captured: dict[str, object] = {}
        real_config = __import__("uvicorn").Config

        def _capture_config(*args: object, **kwargs: object):
            config = real_config(*args, **kwargs)
            captured["timeout_graceful_shutdown"] = config.timeout_graceful_shutdown
            return config

        class _NoRunServer:
            def __init__(self, config: object) -> None:
                self.config = config
                self.servers: list[object] = []
                self.startup = self._noop_startup

            async def _noop_startup(self, sockets: object = None) -> None:
                return None

            def run(self) -> None:
                return None

        monkeypatch.setattr("punt_lux.hub.luxd.uvicorn.Config", _capture_config)
        monkeypatch.setattr("punt_lux.hub.luxd.uvicorn.Server", _NoRunServer)
        # serve() applies the environment's grace period to the process's own
        # setting; a setting of its own keeps that out of every later test.
        monkeypatch.setattr(
            StartSettings,
            "for_process",
            lambda: StartSettings(GraceSetting(GracePeriod.default())),
        )

        serve(port=0)

        assert captured["timeout_graceful_shutdown"] is not None
        assert captured["timeout_graceful_shutdown"] == 10


class TestRestSurfaceMounted:
    """The typed REST surface is live on the same app luxd serves.

    These tests use ``build_app()``, which wires the surface over the process-wide
    Hub singletons via ``RestSurface.for_hub()``. That is deliberate but only safe
    for read-only routes like these — they observe shared state, they never mutate
    it. A test that renders, clears, writes display mode, or otherwise mutates Hub
    state must use the fake-backed ``tests/rest`` ``make_client`` path instead, so
    it runs against a fresh HubDisplay and cannot bleed state across tests.
    """

    def test_health_returns_the_typed_body(self):
        client = TestClient(build_app(), base_url="http://127.0.0.1:8430")
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"
        assert isinstance(resp.json()["sessions"], int)

    def test_a_rest_route_is_reachable(self):
        # A real HTTP request against the assembled app reaches a REST route and
        # gets a typed result — the surface is mounted, not merely importable.
        client = TestClient(build_app(), base_url="http://127.0.0.1:8430")
        resp = client.get("/scenes")
        assert resp.status_code == 200
        body = resp.json()
        assert "scenes" in body
        assert "frames" in body


class _SpyMarker:
    """Records marked scenes; the sweep's replicator stand-in."""

    def __init__(self) -> None:
        self.marked: list[SceneId] = []

    def mark_dirty(self, scene_id: SceneId) -> None:
        self.marked.append(scene_id)

    def mark_menus(self) -> None:  # pragma: no cover - unused by the sweep
        raise AssertionError("sweep never touches menus")


class _IdleFrames:
    """An ExpiryFrames that never has work — a benign sweep."""

    def seconds_until_next(self) -> float | None:
        return None

    def expire_due(self) -> frozenset[SceneId]:
        return frozenset()


class _RaisingWaitFrames:
    """An ExpiryFrames whose wait query always raises — the loop must survive it."""

    def seconds_until_next(self) -> float | None:
        msg = "wait boom"
        raise RuntimeError(msg)

    def expire_due(self) -> frozenset[SceneId]:  # pragma: no cover - never reached
        return frozenset()


class TestPeriodicSweepLifespan:
    """The lifespan helper cancels AND awaits a sweep, which survives a bad cycle.

    Exercised against ``ExpirySweep`` as one concrete ``_PeriodicSweep`` — the
    same helper drives ``LeaseReapSweep`` in production, by the identical
    contract (an async ``run()`` that only returns on cancellation).
    """

    def test_cancels_and_awaits_the_task_on_exit(self) -> None:
        import asyncio

        from punt_lux.hub.expiry_sweep import ExpirySweep
        from punt_lux.hub.hub_lifespan import _periodic_sweep_running

        sweep = ExpirySweep(_IdleFrames(), _SpyMarker())

        async def drive() -> None:
            async with _periodic_sweep_running(sweep, name="frame-expiry") as task:
                assert not task.done()  # running for the block's duration
            assert task.done()  # cancelled and awaited on exit — no pending task
            assert task.cancelled()

        asyncio.run(drive())

    def test_shutdown_is_clean_when_the_sweep_survives_a_raising_wait(self) -> None:
        import asyncio

        from punt_lux.hub.expiry_sweep import ExpirySweep
        from punt_lux.hub.hub_lifespan import _periodic_sweep_running

        sweep = ExpirySweep(_RaisingWaitFrames(), _SpyMarker())

        async def drive() -> None:
            # A raising wait query no longer kills the loop: it backs off the idle
            # poll and keeps running, so the task is alive for the block and the
            # lifespan helper cancels and awaits it cleanly on exit.
            async with _periodic_sweep_running(sweep, name="frame-expiry") as task:
                await asyncio.sleep(0.02)
                assert not task.done()  # survived the raising wait, did not die
            assert task.done()  # cancelled and awaited on exit
            assert task.cancelled()

        asyncio.run(drive())  # exits cleanly — no exception escaped the block


class TestServerConfig:
    """The uvicorn config luxd serves with is the one the observed peer relies on."""

    def test_forwarding_headers_are_not_trusted(self) -> None:
        # TestClient never installs uvicorn's proxy middleware, so a request with
        # X-Forwarded-For proves nothing about it; the setting itself is the
        # contract. With it on, any loopback caller could name its own "observed"
        # host.
        from punt_lux.hub.luxd import _ServerConfig

        config = _ServerConfig(FastAPI(), "127.0.0.1", 0).config()

        assert config.proxy_headers is False

    def test_the_bind_and_shutdown_bound_are_kept(self) -> None:
        from punt_lux.hub.luxd import _ServerConfig

        config = _ServerConfig(FastAPI(), "127.0.0.1", 8123).config()

        assert (config.host, config.port) == ("127.0.0.1", 8123)
        assert config.timeout_graceful_shutdown == 10
        assert config.access_log is False
