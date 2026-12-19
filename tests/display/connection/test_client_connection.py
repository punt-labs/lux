"""ClientConnection: non-blocking read, decode and send over one socket."""

from __future__ import annotations

import socket
from collections.abc import Iterator

import pytest

from punt_lux.display.connection import ClientGeneration
from punt_lux.display.connection.client_connection import ClientConnection
from punt_lux.display.connection.client_writer import ClientWriter
from punt_lux.display.connection.connection_ended_error import ConnectionEndedError
from punt_lux.display.connection.delivery_report import InteractionOutcome
from punt_lux.display.connection.received import Received
from punt_lux.wire.model import (
    MAX_MESSAGE_SIZE,
    AcceptedMessage,
    Message,
    PingMessage,
    PongMessage,
    RejectedMessage,
    RemoteEventHandlerInvocation,
    encode_message,
)
from punt_lux.wire.model.framing import recv_message
from punt_lux.wire.model.messages.wire_vocabulary import DISPLAY_VOCABULARY


@pytest.fixture
def ends() -> Iterator[tuple[ClientConnection, socket.socket]]:
    ours, theirs = socket.socketpair()
    yield (
        ClientConnection(
            ClientGeneration(1),
            ours,
            ClientWriter(),
            is_hub=lambda: False,
            record_error=lambda _s, _w, _m: None,
        ),
        theirs,
    )
    ours.close()
    theirs.close()


def _numbered(message: Message, seq: int) -> bytes:
    return encode_message(message, seq)


def _answers(theirs: socket.socket) -> list[Message]:
    got: list[Message] = []
    while (m := recv_message(theirs, DISPLAY_VOCABULARY, 0.2)) is not None:
        got.append(m)
    return got


class TestReceive:
    def test_nothing_waiting_returns_nothing(
        self, ends: tuple[ClientConnection, socket.socket]
    ) -> None:
        conn, _ = ends
        assert conn.receive(0.0) == Received(())

    def test_a_whole_frame_decodes_and_is_accepted(
        self, ends: tuple[ClientConnection, socket.socket]
    ) -> None:
        conn, theirs = ends
        theirs.sendall(_numbered(PingMessage(ts=1.0), 1))
        assert conn.receive(0.0).messages == (PingMessage(ts=1.0),)
        assert _answers(theirs) == [AcceptedMessage(seq=1)]

    def test_two_frames_in_one_read_decode_in_order(
        self, ends: tuple[ClientConnection, socket.socket]
    ) -> None:
        conn, theirs = ends
        theirs.sendall(
            _numbered(PingMessage(ts=1.0), 1) + _numbered(PingMessage(ts=2.0), 2)
        )
        assert conn.receive(0.0).messages == (PingMessage(ts=1.0), PingMessage(ts=2.0))

    def test_half_a_frame_waits_for_the_rest(
        self, ends: tuple[ClientConnection, socket.socket]
    ) -> None:
        conn, theirs = ends
        frame = _numbered(PingMessage(ts=3.0), 1)
        theirs.sendall(frame[:5])
        assert conn.receive(0.0).messages == ()
        theirs.sendall(frame[5:])
        assert conn.receive(0.0).messages == (PingMessage(ts=3.0),)

    def test_end_of_stream_ends_the_connection(
        self, ends: tuple[ClientConnection, socket.socket]
    ) -> None:
        conn, theirs = ends
        theirs.close()
        with pytest.raises(ConnectionEndedError, match="closed its end"):
            conn.receive(0.0)

    def test_garbage_is_rejected_and_the_connection_stays(
        self, ends: tuple[ClientConnection, socket.socket]
    ) -> None:
        conn, theirs = ends
        theirs.sendall((8).to_bytes(4, "big") + b"not json")
        assert conn.receive(0.0) == Received(())
        assert _answers(theirs) == [RejectedMessage(seq=1, reason="undecodable")]

    def test_a_frame_declaring_more_than_the_maximum_from_a_stranger_ends_it(
        self, ends: tuple[ClientConnection, socket.socket]
    ) -> None:
        conn, theirs = ends
        theirs.sendall((0xFFFFFFF0).to_bytes(4, "big"))
        received = conn.receive(0.0)
        assert received.end == "too_large"
        assert _answers(theirs) == [RejectedMessage(seq=1, reason="too_large")]

    def test_a_frame_out_of_order_is_rejected_and_ends_it(
        self, ends: tuple[ClientConnection, socket.socket]
    ) -> None:
        conn, theirs = ends
        theirs.sendall(_numbered(PingMessage(), 5))
        received = conn.receive(0.0)
        assert (received.messages, received.end) == ((), "out_of_order")

    def test_a_frame_of_a_kind_a_display_never_receives_is_rejected(
        self, ends: tuple[ClientConnection, socket.socket]
    ) -> None:
        conn, theirs = ends
        theirs.sendall(_numbered(PongMessage(), 1) + _numbered(PingMessage(), 2))
        assert conn.receive(0.0).messages == (PingMessage(),)
        assert _answers(theirs)[0] == RejectedMessage(seq=1, reason="undecodable")


class TestOffer:
    def test_an_offered_interaction_is_sent_once_its_bytes_have_left(
        self, ends: tuple[ClientConnection, socket.socket]
    ) -> None:
        conn, _ = ends
        event = RemoteEventHandlerInvocation(element_id="b", action="click")
        assert conn.offer(7, event, 0.0)
        assert conn.outcomes() == (InteractionOutcome(7, "sent"),)

    def test_a_full_buffer_refuses_instead_of_ending_the_connection(self) -> None:
        ours, theirs = socket.socketpair()
        try:
            conn = ClientConnection(
                ClientGeneration(1),
                ours,
                ClientWriter(limit=10),
                is_hub=lambda: False,
                record_error=lambda _s, _w, _m: None,
            )
            event = RemoteEventHandlerInvocation(element_id="b", action="click")
            assert not conn.offer(1, event, 0.0)
        finally:
            ours.close()
            theirs.close()

    def test_an_unsent_interaction_is_reported_at_close(self) -> None:
        ours, theirs = socket.socketpair()
        try:
            ours.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4096)
            conn = ClientConnection(
                ClientGeneration(1),
                ours,
                ClientWriter(),
                is_hub=lambda: False,
                record_error=lambda _s, _w, _m: None,
            )
            big = RemoteEventHandlerInvocation(
                element_id="b", action="click", value="x" * 4_000_000
            )
            assert conn.offer(9, big, 0.0)
            assert conn.outcomes() == ()
            assert conn.outcomes(is_closing=True) == (
                InteractionOutcome(9, "deferred"),
            )
        finally:
            ours.close()
            theirs.close()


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
