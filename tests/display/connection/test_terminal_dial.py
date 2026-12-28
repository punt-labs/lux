"""A Hub's terminal dial crosses the real gates to the real connection thread."""

from __future__ import annotations

import asyncio
import shutil
import socket
import tempfile
import threading
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from punt_lux.display.connection.arrivals import Arrival
from punt_lux.display.connection.link_arrivals import (
    HubTerminalArrival,
    TerminalFrames,
    TerminalOffered,
    TerminalUp,
)
from punt_lux.display.connection.link_requests import (
    HubTerminalRequest,
    TerminalSend,
    TerminalWanted,
)
from punt_lux.display.connection.peer_handler import PeerHandler
from punt_lux.display.display_log import DisplayLog
from punt_lux.hub.handshake_connector import HandshakeConnector
from punt_lux.hub.terminal_tunnel import TerminalTunnel
from punt_lux.wire.model.identity import HubId
from punt_lux.wire.stream.frames import Frame, FrameDecoder, FrameKind
from tests.display.connection.connection_harness import ServedDisplay, wait_for


@contextmanager
def _tunnel(display: Path, daemon: Path) -> Generator[None]:
    """Run one Hub's tunnel on its own loop, as ``luxd`` does."""
    dialer = HandshakeConnector(
        name="lux-hub-terminal", kind="terminal", socket_path=display, auto_spawn=False
    )
    loop = asyncio.new_event_loop()
    stop = asyncio.Event()

    async def serve() -> None:
        async with TerminalTunnel(dialer, daemon).running():
            await stop.wait()

    thread = threading.Thread(target=loop.run_until_complete, args=(serve(),))
    thread.start()
    try:
        yield
    finally:
        loop.call_soon_threadsafe(stop.set)
        thread.join(10)
        loop.close()


def _from_hub(arrivals: list[Arrival]) -> list[object]:
    """Return what arrived on this process's Hub's terminal link."""
    hub = HubId.current()
    return [
        a.arrival
        for a in arrivals
        if isinstance(a, HubTerminalArrival) and a.hub == hub
    ]


def test_terminal_bytes_reach_only_the_dialling_hubs_daemon() -> None:
    hub, frame = HubId.current(), Frame(0, FrameKind.DATA, b"hello")
    root = Path(tempfile.mkdtemp(prefix="lux-"))
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.bind(str(root / "pty.sock"))
    listener.listen(4)
    listener.settimeout(5.0)
    try:
        with (
            ServedDisplay(PeerHandler.standard(DisplayLog())) as server,
            _tunnel(server.path, root / "pty.sock"),
        ):
            assert _from_hub(wait_for(server, 1, 5.0)) == [TerminalOffered()]
            server.thread.outbox.post(HubTerminalRequest(hub, TerminalWanted(5)))
            assert _from_hub(wait_for(server, 1)) == [TerminalUp(5)]
            server.thread.outbox.post(HubTerminalRequest(hub, TerminalSend(frame)))
            peer, _ = listener.accept()
            with peer:
                peer.settimeout(5.0)
                assert FrameDecoder().feed(peer.recv(4096)) == [frame]
                peer.sendall(frame.encode())
                assert _from_hub(wait_for(server, 1)) == [TerminalFrames(5, (frame,))]
    finally:
        listener.close()
        shutil.rmtree(root, ignore_errors=True)
