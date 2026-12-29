"""ClientWriter: buffered, never blocking, stuck after a quiet second."""

from __future__ import annotations

import contextlib
import socket
import ssl
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from punt_lux.display.connection.client_writer import (
    BUFFER_LIMIT_BYTES,
    STUCK_AFTER_SECONDS,
    ClientWriter,
)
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
