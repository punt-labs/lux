"""ClientConnection: non-blocking read, decode and send over one socket."""

from __future__ import annotations

import socket
from collections.abc import Iterator

import pytest

from punt_lux.display.connection import ClientGeneration
from punt_lux.display.connection.client_connection import (
    ClientConnection,
    ConnectionEndedError,
)
from punt_lux.display.connection.client_writer import ClientWriter
from punt_lux.wire.model import (
    MAX_MESSAGE_SIZE,
    PingMessage,
    PongMessage,
    RemoteEventHandlerInvocation,
    encode_message,
)
from punt_lux.wire.model.framing import recv_message
from punt_lux.wire.model.messages.wire_vocabulary import DISPLAY_VOCABULARY


@pytest.fixture
def ends() -> Iterator[tuple[ClientConnection, socket.socket]]:
    ours, theirs = socket.socketpair()
    yield ClientConnection(ClientGeneration(1), ours, ClientWriter()), theirs
    ours.close()
    theirs.close()


class TestReceive:
    def test_nothing_waiting_returns_nothing(
        self, ends: tuple[ClientConnection, socket.socket]
    ) -> None:
        conn, _ = ends
        assert conn.receive() == ()

    def test_a_whole_frame_decodes(
        self, ends: tuple[ClientConnection, socket.socket]
    ) -> None:
        conn, theirs = ends
        theirs.sendall(encode_message(PingMessage(ts=1.0)))
        assert conn.receive() == (PingMessage(ts=1.0),)

    def test_two_frames_in_one_read_decode_in_order(
        self, ends: tuple[ClientConnection, socket.socket]
    ) -> None:
        conn, theirs = ends
        theirs.sendall(
            encode_message(PingMessage(ts=1.0)) + encode_message(PingMessage(ts=2.0))
        )
        assert conn.receive() == (PingMessage(ts=1.0), PingMessage(ts=2.0))

    def test_half_a_frame_waits_for_the_rest(
        self, ends: tuple[ClientConnection, socket.socket]
    ) -> None:
        conn, theirs = ends
        frame = encode_message(PingMessage(ts=3.0))
        theirs.sendall(frame[:5])
        assert conn.receive() == ()
        theirs.sendall(frame[5:])
        assert conn.receive() == (PingMessage(ts=3.0),)

    def test_end_of_stream_ends_the_connection(
        self, ends: tuple[ClientConnection, socket.socket]
    ) -> None:
        conn, theirs = ends
        theirs.close()
        with pytest.raises(ConnectionEndedError, match="closed its end"):
            conn.receive()

    def test_garbage_ends_the_connection(
        self, ends: tuple[ClientConnection, socket.socket]
    ) -> None:
        conn, theirs = ends
        theirs.sendall((8).to_bytes(4, "big") + b"not json")
        with pytest.raises(ConnectionEndedError, match="undecodable"):
            conn.receive()

    def test_a_frame_declaring_more_than_the_maximum_ends_it(
        self, ends: tuple[ClientConnection, socket.socket]
    ) -> None:
        conn, theirs = ends
        theirs.sendall((0xFFFFFFF0).to_bytes(4, "big"))
        with pytest.raises(ConnectionEndedError):
            conn.receive()

    def test_a_frame_of_a_kind_a_display_never_receives_is_skipped(
        self, ends: tuple[ClientConnection, socket.socket]
    ) -> None:
        conn, theirs = ends
        theirs.sendall(encode_message(PongMessage()) + encode_message(PingMessage()))
        assert conn.receive() == (PingMessage(),)


class TestSend:
    def test_a_message_reaches_the_peer(
        self, ends: tuple[ClientConnection, socket.socket]
    ) -> None:
        conn, theirs = ends
        conn.send(PongMessage(ts=4.0), 0.0)
        assert recv_message(theirs, DISPLAY_VOCABULARY, 1.0) == PongMessage(ts=4.0)

    def test_it_reports_pending_bytes_for_the_select(
        self, ends: tuple[ClientConnection, socket.socket]
    ) -> None:
        conn, _ = ends
        assert not conn.wants_write

    def test_a_peer_that_never_reads_gets_the_connection_ended(
        self, ends: tuple[ClientConnection, socket.socket]
    ) -> None:
        conn, theirs = ends
        theirs.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
        big = RemoteEventHandlerInvocation(
            element_id="x", action="click", value="v" * 60000
        )
        for n in range(200):
            conn.send(big, float(n) * 0.001)
            if conn.wants_write:
                break
        assert conn.wants_write
        with pytest.raises(ConnectionEndedError, match="stuck"):
            conn.flush(100.0)

    def test_a_closed_peer_ends_the_connection_on_send(
        self, ends: tuple[ClientConnection, socket.socket]
    ) -> None:
        conn, theirs = ends
        theirs.close()
        with pytest.raises(ConnectionEndedError, match="write failed"):
            conn.send(PongMessage(), 0.0)

    def test_a_reply_over_the_frame_maximum_ends_the_connection(
        self, ends: tuple[ClientConnection, socket.socket]
    ) -> None:
        conn, _ = ends
        huge = RemoteEventHandlerInvocation(
            element_id="x", action="click", value="v" * (MAX_MESSAGE_SIZE + 1)
        )
        with pytest.raises(ConnectionEndedError, match="cannot be encoded"):
            conn.send(huge, 0.0)
