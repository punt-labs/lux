"""An asynchronous Display refusal must not strand a saved Room choice."""

from __future__ import annotations

import asyncio
import os
import socket
import tempfile
from typing import TYPE_CHECKING

import pytest

from punt_lux.hub.cross_host_connector import CrossHostConnector
from punt_lux.hub.cross_host_link import CrossHostEndpoint
from punt_lux.hub.dial_generation import DialEnds, DialGeneration
from punt_lux.hub.handshake_connector import HandshakeConnector
from punt_lux.hub.handshake_outcome import HandshakeResult
from punt_lux.hub.inbound_router import InboundRouter
from punt_lux.hub.interaction_handlers import InteractionHandlers
from punt_lux.kernel.hub_paths import HubPaths
from punt_lux.wire.mesh.roster import MeshRoster
from punt_lux.wire.model import ReadyMessage
from punt_lux.wire.model.messages.connect_message import MeshRefused, MeshRosterMessage
from tests.display._mtls_harness import MtlsMaterial
from tests.hub.mesh.test_mesh_admin import _ask

if TYPE_CHECKING:
    from pathlib import Path

    from punt_lux.hub.mesh.roster_handoff import RosterSession


@pytest.mark.parametrize("reason", [MeshRefused("busy"), MeshRefused("registration")])
def test_refusal_on_open_dial(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reason: MeshRefused
) -> None:
    monkeypatch.setenv("HOME", tempfile.mkdtemp(prefix="lux-"))
    monkeypatch.delenv("LUX_HOME", raising=False)
    context = MtlsMaterial(tmp_path).trusted_client_context("hub.example")
    context.check_hostname = True
    endpoint = CrossHostEndpoint("display.example", 9443, context)
    path = HubPaths().dir / f"mesh-{os.getpid()}.sock"
    router = InboundRouter(InteractionHandlers())

    async def exercise(ours: socket.socket) -> None:
        loop = asyncio.get_running_loop()
        sent: asyncio.Queue[RosterSession] = asyncio.Queue()

        def announce(session: RosterSession) -> None:
            loop.call_soon_threadsafe(sent.put_nowait, session)

        admin = endpoint.mesh_controls(announce)
        async with admin.running():
            await _ask(path, "on", layout="blue", host="127.0.0.1", port=8444)
            first = await asyncio.wait_for(sent.get(), 3)
            result = HandshakeResult(ours, "pair", ReadyMessage(), mesh=first)

            def connected(*_: object) -> socket.socket:
                return ours

            def handshake(*_: object) -> HandshakeResult:
                return result

            monkeypatch.setattr(CrossHostConnector, "_open_tls", connected)
            monkeypatch.setattr(HandshakeConnector, "complete_handshake", handshake)
            monkeypatch.setattr(DialGeneration, "is_tls", property(lambda _: True))
            dial = DialGeneration(
                endpoint.scene_dialer("lux").dial(3),
                DialEnds(retire=lambda _g, _c: True, by_writer=lambda _g, _c: True),
            )
            try:
                await asyncio.to_thread(router.route, dial, reason)
                status = await _ask(path, "status")
                assert reason.reason in status and "retrying" in status
                retry = await asyncio.wait_for(sent.get(), 4)
                assert retry.declaration == first.declaration
                retry.close()
                assert reason.reason in await _ask(path, "status")
                roster = MeshRoster("blue", 1, (first.declaration.peer,))
                router.route(dial, MeshRosterMessage(roster))
                assert reason.reason not in await _ask(path, "status")
                router.route(dial, reason, inline=True)
                assert await _ask(path, "off") == "Room sharing off."
                latest = await asyncio.wait_for(sent.get(), 3)
                assert latest.declaration.action == "withdraw"
                latest.close()
                router.route(dial, reason)
                assert reason.reason not in await _ask(path, "status")
            finally:
                dial.shut()

    ours, theirs = socket.socketpair()
    with ours, theirs:
        asyncio.run(exercise(ours))
