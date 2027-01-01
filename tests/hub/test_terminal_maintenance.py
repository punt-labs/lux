"""Check request-local terminal authority through the ASGI middleware."""

import asyncio
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI

from punt_lux.hub.terminal_maintenance import TerminalMaintenance
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.identity_headers import ClientHeaders
from punt_lux.wire.model.terminal_origin import TerminalOrigin
from tests.hub.test_room_placement import SESSION
from tests.rest._fakes import DEFAULT_CONNECTION


def test_key_authorizes_only_the_dispatch_owner_and_maintenance_paths(
    tmp_path: Path,
) -> None:
    daemon = ClientIdentity.terminal_daemon(30)
    TerminalMaintenance.publish(tmp_path)
    key = (tmp_path / "pty.key").read_text()
    headers = ClientHeaders.to_wire(daemon) | {"X-Lux-PTY-Key": key}
    app = FastAPI()

    @app.get("/{path:path}")
    async def probe(path: str) -> bool:
        assert not TerminalMaintenance.permits(DEFAULT_CONNECTION)
        if path == "scenes/error":
            assert TerminalMaintenance.permits(daemon.connection_id)
            raise RuntimeError("dispatch failed")
        return TerminalMaintenance.permits(daemon.connection_id)

    async def exercise() -> None:
        transport = httpx.ASGITransport(app=TerminalMaintenance(app))
        async with httpx.AsyncClient(
            transport=transport, base_url="http://hub"
        ) as http:
            for path in ("/scenes", "/scenes/panel", "/menus/callbacks"):
                assert (await http.get(path, headers=headers)).json() is True
                assert not TerminalMaintenance.permits(daemon.connection_id)
            for path in ("/scenes-other", "/menus/callbacks/extra", "/room"):
                assert (await http.get(path, headers=headers)).json() is False
            with pytest.raises(RuntimeError, match="dispatch failed"):
                await http.get("/scenes/error", headers=headers)
            assert not TerminalMaintenance.permits(daemon.connection_id)
            duplicate = [*headers.items(), ("x-lux-pty-key", key)]
            origin = headers | {TerminalOrigin.HEADER: SESSION}
            for invalid in (duplicate, origin):
                response = await http.get("/scenes", headers=invalid)
                assert response.status_code == 409
                assert response.json()["retryable"] is False

    asyncio.run(exercise())
