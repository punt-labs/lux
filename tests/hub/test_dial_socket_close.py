"""Closing a TLS dial never lets a concurrent send leave in the clear."""

from __future__ import annotations

import contextlib
import socket
import threading
import time
from typing import TYPE_CHECKING, cast

import pytest

from punt_lux.hub.dial_socket import DialSocket
from punt_lux.hub.handshake_outcome import HandshakeResult
from punt_lux.wire.model import ReadyMessage
from tests.kernel.test_tls_residue import TlsLinks

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    from punt_lux.hub.reply_sink import ReplySink

_SECRET = b"SCENE-TEXT"


@pytest.fixture
def links(tmp_path: Path) -> Iterator[TlsLinks]:
    opened = TlsLinks(tmp_path)
    yield opened
    opened.close()


def _dial(sock: socket.socket) -> DialSocket:
    result = HandshakeResult(sock, "display", ReadyMessage())
    return DialSocket(result, cast("ReplySink", object()), require_open=lambda: None)


def test_a_send_during_close_puts_no_plaintext_on_the_wire(
    links: TlsLinks, monkeypatch: pytest.MonkeyPatch
) -> None:
    mine, peer = links.pair()
    mine.settimeout(None)
    real = socket.socket.shutdown

    def send_first(sock: socket.socket, how: int) -> None:
        # Stands for another thread's send, landing as TCP is about to go down.
        with contextlib.suppress(OSError):
            sock.send(_SECRET)
        real(sock, how)

    monkeypatch.setattr(socket.socket, "shutdown", send_first)

    _dial(mine).close()

    peer.settimeout(5.0)
    wire = b""
    while chunk := socket.socket.recv(peer, 65536):  # under TLS: the raw bytes
        wire += chunk
    assert wire
    assert _SECRET not in wire


def _read(sock: socket.socket) -> None:
    sock.recv(1)


def _write(sock: socket.socket) -> None:
    while True:
        sock.sendall(b"y" * 65536)  # the peer never reads, so this blocks


@pytest.mark.parametrize("blocked_in", [_read, _write], ids=["reader", "writer"])
def test_close_wakes_a_blocked_thread(
    links: TlsLinks, blocked_in: Callable[[socket.socket], None]
) -> None:
    mine, _ = links.pair()
    mine.settimeout(None)

    def block() -> None:
        with contextlib.suppress(OSError):
            blocked_in(mine)

    thread = threading.Thread(target=block, daemon=True)
    thread.start()
    time.sleep(0.2)
    assert thread.is_alive()

    _dial(mine).close()

    thread.join(5.0)
    assert not thread.is_alive()
