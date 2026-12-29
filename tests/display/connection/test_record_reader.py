"""RecordReader: a plain or TLS socket read into a frame reader."""

from __future__ import annotations

import socket
import ssl
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from punt_lux.display.connection.record_reader import RecordReader
from punt_lux.display.connection.stream_ended_error import StreamEndedError
from punt_lux.wire.model import FrameReader
from tests.kernel.test_tls_residue import TlsLinks


def test_what_the_socket_holds_reaches_the_reader() -> None:
    ours, theirs = socket.socketpair()
    ours.settimeout(0.0)
    theirs.sendall(b"abc")
    reader = FrameReader()
    RecordReader(ours, reader).read()
    assert reader.buffer_size == 3
    ours.close()
    theirs.close()


def test_an_empty_socket_is_not_an_error() -> None:
    ours, theirs = socket.socketpair()
    ours.settimeout(0.0)
    RecordReader(ours, FrameReader()).read()
    ours.close()
    theirs.close()


def test_end_of_stream_ends_the_stream() -> None:
    ours, theirs = socket.socketpair()
    theirs.close()
    with pytest.raises(StreamEndedError):
        RecordReader(ours, FrameReader()).read()
    ours.close()


def test_a_tls_read_that_wants_to_write_is_waited_on_not_ended() -> None:
    sock = MagicMock(spec=socket.socket)
    sock.recv.side_effect = ssl.SSLWantWriteError
    records = RecordReader(sock, FrameReader())
    records.read()
    assert records.is_wanting_write


def test_the_want_clears_on_the_next_successful_read() -> None:
    sock = MagicMock(spec=socket.socket)
    sock.recv.side_effect = [ssl.SSLWantWriteError, b"xy"]
    reader = FrameReader()
    records = RecordReader(sock, reader)
    records.read()
    records.read()
    assert not records.is_wanting_write
    assert reader.buffer_size == 2


def test_records_openssl_buffered_are_drained_in_the_same_pass() -> None:
    sock = MagicMock(spec=ssl.SSLSocket)
    sock.recv.side_effect = [b"ab", b"cd"]
    sock.pending.side_effect = [1, 0]
    reader = FrameReader()
    RecordReader(sock, reader).read()
    assert reader.buffer_size == 4


def test_a_failed_tls_read_leaves_the_other_clients_reading(tmp_path: Path) -> None:
    links = TlsLinks(tmp_path)
    healthy, _ = links.pair()
    dead, _ = links.pair()
    socket.socket.shutdown(dead, socket.SHUT_RDWR)

    with pytest.raises(StreamEndedError):
        RecordReader(dead, FrameReader()).read()

    RecordReader(healthy, FrameReader()).read()
    links.close()
