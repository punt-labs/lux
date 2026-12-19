"""FrameAcceptance: every numbered frame is answered as it is read."""

from __future__ import annotations

import socket
from typing import TYPE_CHECKING

import pytest

from punt_lux.display.connection.frame_acceptance import FrameAcceptance
from punt_lux.display.connection.record_reader import RecordReader
from punt_lux.wire.model import (
    AcceptedMessage,
    ConnectMessage,
    FrameReader,
    PingMessage,
    RejectedMessage,
    encode_message,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator


type Build = Callable[..., FrameAcceptance]


@pytest.fixture
def sockets() -> Iterator[tuple[socket.socket, socket.socket]]:
    ours, theirs = socket.socketpair()
    ours.settimeout(0.0)
    yield ours, theirs
    ours.close()
    theirs.close()


@pytest.fixture
def acceptance_of(
    sockets: tuple[socket.socket, socket.socket],
) -> Build:
    """Build a FrameAcceptance over a socket the peer has already written to."""
    ours, theirs = sockets

    def build(*frames: bytes, is_hub: bool = False) -> FrameAcceptance:
        reader = FrameReader()
        theirs.sendall(b"".join(frames))
        RecordReader(ours, reader).read()
        return FrameAcceptance(
            reader,
            is_hub=lambda: is_hub,
            record_error=lambda _s, _w, _m: None,
        )

    return build


def test_each_decoded_frame_is_accepted_by_its_number(
    acceptance_of: Callable[..., FrameAcceptance],
) -> None:
    result = acceptance_of(
        encode_message(PingMessage(ts=1.0), 1), encode_message(PingMessage(ts=2.0), 2)
    ).read()
    assert result.answers == (AcceptedMessage(seq=1), AcceptedMessage(seq=2))
    assert len(result.messages) == 2
    assert result.end is None


def test_a_skipped_number_is_rejected_and_ends_the_connection(
    acceptance_of: Callable[..., FrameAcceptance],
) -> None:
    result = acceptance_of(encode_message(PingMessage(), 3)).read()
    assert result.answers == (RejectedMessage(seq=3, reason="out_of_order"),)
    assert (result.messages, result.end) == ((), "out_of_order")


def test_an_unnumbered_frame_is_out_of_order(
    acceptance_of: Callable[..., FrameAcceptance],
) -> None:
    result = acceptance_of(encode_message(PingMessage())).read()
    assert result.end == "out_of_order"


def test_a_connect_for_another_protocol_is_rejected_and_ends_it(
    acceptance_of: Callable[..., FrameAcceptance],
) -> None:
    connect = ConnectMessage(name="n", kind="hub", hub_id="h:1", protocol="0.1")
    result = acceptance_of(encode_message(connect, 1)).read()
    assert result.answers == (RejectedMessage(seq=1, reason="protocol_version"),)
    assert result.end == "protocol_version"


def test_nothing_after_a_refusal_is_handled(
    acceptance_of: Callable[..., FrameAcceptance],
) -> None:
    result = acceptance_of(
        encode_message(PingMessage(), 7), encode_message(PingMessage(), 8)
    ).read()
    assert len(result.answers) == 1
    assert result.messages == ()


def test_a_body_that_is_not_json_is_rejected_and_the_stream_stays_aligned(
    acceptance_of: Callable[..., FrameAcceptance],
) -> None:
    bad = (8).to_bytes(4, "big") + b"not json"
    result = acceptance_of(bad, encode_message(PingMessage(), 2)).read()
    assert result.answers == (
        RejectedMessage(seq=1, reason="undecodable"),
        AcceptedMessage(seq=2),
    )
    assert result.end is None
