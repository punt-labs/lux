"""ClientWriter: buffered, never blocking, stuck after a quiet second."""

from __future__ import annotations

import contextlib
import select
import socket
import ssl
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from punt_lux.display.connection.client_writer import (
    BUFFER_LIMIT_BYTES,
    STUCK_AFTER_SECONDS,
    ClientWriter,
)
from punt_lux.display.connection.connection_ended_error import ConnectionEndedError
from punt_lux.display.connection.send_side import SendSide
from tests.kernel.test_tls_residue import TlsLinks


@pytest.fixture
def pair() -> Iterator[tuple[socket.socket, socket.socket]]:
    left, right = socket.socketpair()
    left.setblocking(False)
    left.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4096)
    right.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
    yield left, right
    left.close()
    right.close()


class TestFlush:
    def test_a_small_frame_leaves_at_once(
        self, pair: tuple[socket.socket, socket.socket]
    ) -> None:
        sender, receiver = pair
        writer = ClientWriter()
        assert writer.append(b"hello", 0.0)
        writer.flush(sender, 0.0)
        assert (receiver.recv(10), writer.pending_bytes > 0) == (b"hello", False)

    def test_what_the_socket_will_not_take_stays_buffered(
        self, pair: tuple[socket.socket, socket.socket]
    ) -> None:
        sender, _ = pair
        writer = ClientWriter()
        writer.append(b"x" * 1_000_000, 0.0)
        writer.flush(sender, 0.0)
        assert writer.pending_bytes > 0

    def test_flush_never_blocks_on_a_full_socket(
        self, pair: tuple[socket.socket, socket.socket]
    ) -> None:
        sender, _ = pair
        writer = ClientWriter()
        writer.append(b"x" * 1_000_000, 0.0)
        writer.flush(sender, 0.0)
        writer.flush(sender, 0.1)  # returns: the second call finds the socket full

    def test_bytes_arrive_whole_and_in_order_across_flushes(
        self, pair: tuple[socket.socket, socket.socket]
    ) -> None:
        sender, receiver = pair
        writer = ClientWriter()
        payload = bytes(range(256)) * 400
        writer.append(payload, 0.0)
        got = bytearray()
        receiver.settimeout(2.0)
        while len(got) < len(payload):
            writer.flush(sender, 0.0)
            got.extend(receiver.recv(65536))
        assert bytes(got) == payload

    def test_a_broken_socket_raises_oserror(
        self, pair: tuple[socket.socket, socket.socket]
    ) -> None:
        sender, receiver = pair
        receiver.close()
        writer = ClientWriter()
        writer.append(b"x", 0.0)
        with pytest.raises(OSError):
            writer.flush(sender, 0.0)


class TestLimit:
    def test_a_buffer_over_its_limit_is_refused(self) -> None:
        writer = ClientWriter(limit=10)
        assert writer.append(b"x" * 10, 0.0)
        assert not writer.append(b"y", 0.0)

    def test_a_refused_append_changes_nothing(self) -> None:
        writer = ClientWriter(limit=4)
        writer.append(b"abc", 0.0)
        writer.append(b"toolong", 0.0)
        assert writer.pending_bytes > 0


class TestStuck:
    def test_an_empty_writer_is_never_stuck(self) -> None:
        assert not ClientWriter().is_stuck(1e9)

    def test_waiting_bytes_are_stuck_after_the_patience(self) -> None:
        writer = ClientWriter(patience=1.0)
        writer.append(b"x", 10.0)
        assert (writer.is_stuck(10.9), writer.is_stuck(11.0)) == (False, True)

    def test_progress_restarts_the_clock(
        self, pair: tuple[socket.socket, socket.socket]
    ) -> None:
        sender, receiver = pair
        writer = ClientWriter(patience=1.0)
        writer.append(b"x" * 1_000_000, 0.0)
        writer.flush(sender, 0.0)
        receiver.setblocking(False)
        with contextlib.suppress(BlockingIOError):
            while receiver.recv(65536):  # the peer reads what is in flight
                pass
        writer.flush(sender, 0.9)
        assert not writer.is_stuck(1.5)

    def test_the_clock_starts_when_bytes_first_wait(self) -> None:
        writer = ClientWriter(patience=1.0)
        writer.append(b"x", 100.0)
        assert not writer.is_stuck(100.5)

    def test_seconds_until_stuck_counts_down_to_zero(self) -> None:
        writer = ClientWriter(patience=1.0)
        writer.append(b"x", 5.0)
        assert (writer.seconds_until_stuck(5.25), writer.seconds_until_stuck(9.0)) == (
            0.75,
            0.0,
        )


class TestDefaults:
    def test_the_buffer_limit_is_thirty_two_mebibytes(self) -> None:
        writer = ClientWriter()
        assert BUFFER_LIMIT_BYTES == 32 * 1024 * 1024
        assert writer.append(b"x" * BUFFER_LIMIT_BYTES, 0.0)
        assert not writer.append(b"x", 0.0)

    def test_the_patience_is_one_second(self) -> None:
        writer = ClientWriter()
        writer.append(b"x", 0.0)
        assert STUCK_AFTER_SECONDS == 1.0
        assert (writer.is_stuck(0.999), writer.is_stuck(1.0)) == (False, True)


class TestPartialSends:
    def test_a_large_frame_arrives_whole_across_many_partial_sends(
        self, pair: tuple[socket.socket, socket.socket]
    ) -> None:
        sender, receiver = pair
        data = bytes(range(256)) * 4000
        writer = ClientWriter()
        writer.append(data, 0.0)
        received = bytearray()
        receiver.settimeout(0.0)
        while writer.pending_bytes > 0:
            writer.flush(sender, 0.0)
            with contextlib.suppress(BlockingIOError):
                while chunk := receiver.recv(65536):
                    received.extend(chunk)
        with contextlib.suppress(BlockingIOError):
            while chunk := receiver.recv(65536):
                received.extend(chunk)
        assert bytes(received) == data

    def test_a_frame_appended_after_a_partial_send_follows_the_rest(
        self, pair: tuple[socket.socket, socket.socket]
    ) -> None:
        sender, receiver = pair
        writer = ClientWriter()
        writer.append(b"a" * 200_000, 0.0)
        writer.flush(sender, 0.0)
        writer.append(b"END", 0.0)
        received = bytearray()
        receiver.settimeout(0.0)
        while writer.pending_bytes > 0 or not received.endswith(b"END"):
            writer.flush(sender, 0.0)
            with contextlib.suppress(BlockingIOError):
                while chunk := receiver.recv(65536):
                    received.extend(chunk)
        assert bytes(received) == b"a" * 200_000 + b"END"


class TestPatienceByTransport:
    def test_a_direct_link_is_not_stuck_before_the_system_gives_up(
        self, tmp_path: Path
    ) -> None:
        links = TlsLinks(tmp_path)
        direct, _ = links.pair()
        writer = ClientWriter.serving(direct)
        writer.append(b"x", 0.0)
        assert (writer.is_stuck(30.0), writer.is_stuck(31.0)) == (False, True)
        links.close()

    def test_a_link_on_one_machine_is_stuck_after_one_second(
        self, pair: tuple[socket.socket, socket.socket]
    ) -> None:
        writer = ClientWriter.serving(pair[0])
        writer.append(b"x", 0.0)
        assert (writer.is_stuck(0.999), writer.is_stuck(1.0)) == (False, True)


_PATIENCE = 0.3
_REPLY_BYTES = 2 * 1024 * 1024
# macOS wakes a sender only once some 300 KB has drained, which this reader takes
# over half a second to do; a longer reply outlasts a patience well clear of that.
_SLOW_READER_PATIENCE = 2.0
_LONG_REPLY_BYTES = 3 * _REPLY_BYTES


def _narrow_pair(links: TlsLinks) -> tuple[ssl.SSLSocket, ssl.SSLSocket]:
    """Return a TLS pair whose small buffers make a large reply wait."""
    mine, peer = links.pair()
    mine.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 65536)
    peer.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 65536)
    return mine, peer


class TestTlsLink:
    def test_a_silent_peer_is_severed_after_the_patience(self, tmp_path: Path) -> None:
        links = TlsLinks(tmp_path)
        mine, _ = _narrow_pair(links)
        writer = ClientWriter(patience=_PATIENCE)
        side = SendSide(mine, writer)
        began = time.monotonic()
        writer.append(b"x" * _REPLY_BYTES, began)

        with pytest.raises(ConnectionEndedError, match="stuck"):
            while time.monotonic() - began < 4 * _PATIENCE:
                now = time.monotonic()
                side.flush(now)
                # zero on an open connection is a select loop that spins
                assert side.seconds_until_stuck(now) > 0
                time.sleep(0.02)
        links.close()

    def test_a_slow_reader_gets_the_whole_reply(self, tmp_path: Path) -> None:
        links = TlsLinks(tmp_path)
        mine, peer = _narrow_pair(links)
        got = bytearray()

        def read() -> None:
            while len(got) < _LONG_REPLY_BYTES:
                got.extend(peer.recv(16384))
                time.sleep(0.01)  # the whole reply takes longer than the patience

        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        writer = ClientWriter(patience=_SLOW_READER_PATIENCE)
        side = SendSide(mine, writer)
        began = time.monotonic()
        writer.append(b"x" * _LONG_REPLY_BYTES, began)
        while writer.pending_bytes > 0:
            side.flush(time.monotonic())
            select.select([], [mine], [], 0.05)
        took = time.monotonic() - began
        reader.join(5.0)

        assert (len(got), took > _SLOW_READER_PATIENCE) == (_LONG_REPLY_BYTES, True)
        links.close()

    @pytest.mark.parametrize("wanted", [ssl.SSLWantWriteError, ssl.SSLWantReadError])
    def test_a_retry_offers_the_same_bytes_after_the_buffer_grows(
        self, wanted: type[ssl.SSLError]
    ) -> None:
        offered: list[bytes] = []

        def send(view: memoryview) -> int:
            offered.append(bytes(view))
            if len(offered) == 1:
                raise wanted
            return len(view)

        sock = MagicMock(spec=ssl.SSLSocket)
        sock.send.side_effect = send
        writer = ClientWriter()
        writer.append(b"a" * 100, 0.0)
        writer.flush(sock, 0.0)
        writer.append(b"b" * 100, 0.0)
        writer.flush(sock, 0.0)

        assert offered == [b"a" * 100, b"a" * 100, b"b" * 100]

    @pytest.mark.parametrize(
        ("kind", "lengths"),
        [(ssl.SSLSocket, [16384, 16384, 7232]), (socket.socket, [40000])],
    )
    def test_only_a_tls_socket_is_handed_a_record_at_a_time(
        self, kind: type[socket.socket], lengths: list[int]
    ) -> None:
        offered: list[int] = []

        def send(view: memoryview) -> int:
            offered.append(len(view))
            return len(view)

        sock = MagicMock(spec=kind)
        sock.send.side_effect = send
        writer = ClientWriter()
        writer.append(b"x" * 40000, 0.0)
        writer.flush(sock, 0.0)

        assert offered == lengths


def test_a_dead_tls_client_leaves_the_others_waiting(tmp_path: Path) -> None:
    links = TlsLinks(tmp_path)
    healthy, _ = links.pair()
    dead, dead_peer = links.pair()
    dead_peer.close()
    time.sleep(0.05)
    writer = ClientWriter()

    with pytest.raises(BrokenPipeError):
        for _ in range(100):
            writer.append(b"y" * 100, 0.0)
            writer.flush(dead, 0.0)
            time.sleep(0.01)

    with pytest.raises(ssl.SSLWantReadError):
        healthy.recv(1)
    links.close()
