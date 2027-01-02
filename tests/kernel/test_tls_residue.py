"""A failed TLS call leaves nothing on its thread for the next socket to trip on."""

from __future__ import annotations

import select
import socket
import ssl
import struct
import threading
import time
from typing import TYPE_CHECKING, Self, final

import pytest

from punt_lux.kernel.tls_residue import TLS_CALL
from tests.display._mtls_harness import MtlsMaterial

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path


@final
class TlsLinks:
    """Real mutual-TLS connections over loopback, closed together."""

    _server: ssl.SSLContext
    _client: ssl.SSLContext
    _open: list[socket.socket]

    def __new__(cls, scratch: Path) -> Self:
        self = super().__new__(cls)
        material = MtlsMaterial(scratch)
        self._server = material.server_context()
        self._client = material.trusted_client_context("hub.example.com")
        self._open = []
        return self

    def pair(self) -> tuple[ssl.SSLSocket, ssl.SSLSocket]:
        """Return a connected, non-blocking client and its blocking peer."""
        accepted: list[ssl.SSLSocket] = []
        with socket.create_server(("127.0.0.1", 0)) as listener:

            def accept() -> None:
                raw, _ = listener.accept()
                accepted.append(self._server.wrap_socket(raw, server_side=True))

            thread = threading.Thread(target=accept)
            thread.start()
            mine = self._client.wrap_socket(
                socket.create_connection(listener.getsockname())
            )
            thread.join()
        peer = accepted[0]
        self._open += [mine, peer]
        # Take in the session tickets, so the next read has nothing to return.
        peer.sendall(b"x")
        assert mine.recv(1) == b"x"
        mine.settimeout(0.0)
        return mine, peer

    def close(self) -> None:
        for sock in self._open:
            sock.close()

    @staticmethod
    def reset_peer(local: ssl.SSLSocket, peer: ssl.SSLSocket) -> None:
        """Reset the connection and wait for the local read to see it."""
        _reset(peer)
        assert select.select([local], [], [], 2)[0], "peer reset did not arrive"


# After a reset, Linux fails the next write with ECONNRESET and macOS with EPIPE.
_RESET_FAILURES = (ConnectionResetError, BrokenPipeError)


def _fin(peer: ssl.SSLSocket) -> None:
    peer.close()


def _reset(peer: ssl.SSLSocket) -> None:
    linger = struct.pack("ii", 1, 0)
    peer.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, linger)
    peer.close()


def _fail_writing(sock: ssl.SSLSocket) -> OSError:
    for _ in range(100):
        try:
            with TLS_CALL:
                sock.send(b"y" * 100)
        except OSError as error:
            return error
        time.sleep(0.01)
    raise AssertionError("the write to a dead peer never failed")


def _assert_waits(sock: ssl.SSLSocket) -> None:
    with pytest.raises(ssl.SSLWantReadError):
        sock.recv(1)


@pytest.fixture
def links(tmp_path: Path) -> Iterator[TlsLinks]:
    opened = TlsLinks(tmp_path)
    yield opened
    opened.close()


@pytest.mark.parametrize(
    ("kill", "failures"),
    [(_fin, (BrokenPipeError,)), (_reset, _RESET_FAILURES)],
    ids=["closed", "reset"],
)
def test_a_failed_write_leaves_the_other_links_waiting(
    links: TlsLinks,
    kill: Callable[[ssl.SSLSocket], None],
    failures: tuple[type[OSError], ...],
) -> None:
    healthy, _ = links.pair()
    dead, dead_peer = links.pair()
    kill(dead_peer)
    time.sleep(0.05)

    assert isinstance(_fail_writing(dead), failures)

    _assert_waits(healthy)


def test_a_failed_read_leaves_the_other_links_waiting(links: TlsLinks) -> None:
    healthy, _ = links.pair()
    dead, peer = links.pair()
    links.reset_peer(dead, peer)

    with pytest.raises(_RESET_FAILURES), TLS_CALL:
        dead.recv(1)

    _assert_waits(healthy)


@pytest.mark.parametrize(
    ("is_reset", "failures"),
    [(False, (BrokenPipeError,)), (True, _RESET_FAILURES)],
    ids=["shut", "reset"],
)
def test_a_failed_handshake_leaves_the_other_links_waiting(
    links: TlsLinks, *, is_reset: bool, failures: tuple[type[OSError], ...]
) -> None:
    healthy, _ = links.pair()
    with socket.create_server(("127.0.0.1", 0)) as listener:
        raw = socket.create_connection(listener.getsockname())
        other, _ = listener.accept()
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.check_hostname = False
    with context.wrap_socket(raw, do_handshake_on_connect=False) as dialling:
        if is_reset:
            linger = struct.pack("ii", 1, 0)
            other.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, linger)
            other.close()
        else:
            socket.socket.shutdown(dialling, socket.SHUT_WR)
        time.sleep(0.05)
        with pytest.raises(failures), TLS_CALL:
            dialling.do_handshake()
        other.close()

    _assert_waits(healthy)


def test_a_clearing_that_fails_keeps_the_callers_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(*_args: object, **_kwargs: object) -> None:
        raise ssl.SSLError("no protocols available")

    monkeypatch.setattr(ssl.SSLContext, "wrap_bio", broken)

    with pytest.raises(BrokenPipeError), TLS_CALL:
        raise BrokenPipeError
