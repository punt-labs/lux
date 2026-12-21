"""NumberedFrames: a numbered stream read a frame at a time, never losing its place."""

from __future__ import annotations

import struct

import pytest

from punt_lux.wire.model import (
    HEADER_SIZE,
    MAX_MESSAGE_SIZE,
    ConnectMessage,
    FrameReader,
    PingMessage,
    encode_message,
)
from punt_lux.wire.model.frame_header import HEADER_FORMAT
from punt_lux.wire.model.messages.wire_vocabulary import CLIENT_VOCABULARY
from punt_lux.wire.model.numbered_frames import (
    DISCARD_CAP_BYTES,
    Arrival,
    Numbered,
    NumberedFrames,
    Oversize,
    Undecodable,
)


def _frames() -> tuple[FrameReader, NumberedFrames]:
    reader = FrameReader()
    return reader, NumberedFrames(reader, CLIENT_VOCABULARY)


def _arrivals(frames: NumberedFrames, *, discard: bool = False) -> list[Arrival]:
    return list(frames.arrivals(lambda: discard))


def _raw(body: bytes) -> bytes:
    return struct.pack(HEADER_FORMAT, len(body)) + body


class TestNumberedArrivals:
    def test_each_frame_arrives_with_its_number(self) -> None:
        reader, frames = _frames()
        reader.feed(encode_message(PingMessage(ts=1.0), seq=1))
        reader.feed(encode_message(PingMessage(ts=2.0), seq=2))
        assert _arrivals(frames) == [
            Numbered(1, PingMessage(ts=1.0)),
            Numbered(2, PingMessage(ts=2.0)),
        ]

    @pytest.mark.parametrize("seq", [None, "1", 1.5, True])
    def test_a_missing_or_malformed_number_reads_as_none(self, seq: object) -> None:
        reader, frames = _frames()
        body = (
            b'{"type": "ping", "seq": %s}'
            % repr(seq)
            .replace("None", "null")
            .replace("True", "true")
            .replace("'", '"')
            .encode()
        )
        reader.feed(_raw(body) if seq is not None else encode_message(PingMessage()))
        (arrival,) = _arrivals(frames)
        assert isinstance(arrival, Numbered)
        assert arrival.seq is None

    def test_a_partial_frame_waits(self) -> None:
        reader, frames = _frames()
        wire = encode_message(PingMessage(), seq=1)
        reader.feed(wire[:-2])
        assert _arrivals(frames) == []
        reader.feed(wire[-2:])
        assert len(_arrivals(frames)) == 1

    def test_admit_counts_frames_in_order(self) -> None:
        _, frames = _frames()
        assert (frames.admit(1), frames.admit(2), frames.expected) == (True, True, 3)

    def test_admit_refuses_a_number_out_of_order_and_does_not_advance(self) -> None:
        _, frames = _frames()
        assert (frames.admit(2), frames.admit(None), frames.expected) == (
            False,
            False,
            1,
        )

    def test_a_connect_message_carries_the_protocol_it_declares(self) -> None:
        reader, frames = _frames()
        connect = ConnectMessage(name="n", kind="hub", hub_id="h", protocol="0.10")
        reader.feed(encode_message(connect, seq=1))
        (arrival,) = _arrivals(frames)
        assert arrival == Numbered(1, connect)


class TestUndecodable:
    def test_a_body_that_is_not_json_is_consumed_and_the_stream_stays_aligned(
        self,
    ) -> None:
        reader, frames = _frames()
        reader.feed(_raw(b"not json"))
        reader.feed(encode_message(PingMessage(), seq=2))
        first, second = _arrivals(frames)
        assert isinstance(first, Undecodable)
        assert isinstance(second, Numbered)
        assert frames.admit(second.seq)

    def test_a_kind_outside_the_vocabulary_is_undecodable(self) -> None:
        reader, frames = _frames()
        reader.feed(_raw(b'{"type": "ready", "seq": 1}'))
        (arrival,) = _arrivals(frames)
        assert isinstance(arrival, Undecodable)

    def test_the_number_it_was_owed_is_the_next_expected(self) -> None:
        reader, frames = _frames()
        reader.feed(_raw(b"[]"))
        (arrival,) = _arrivals(frames)
        assert isinstance(arrival, Undecodable)
        assert (arrival.seq, frames.expected) == (1, 2)


class TestOversize:
    @staticmethod
    def _header(length: int) -> bytes:
        return struct.pack(HEADER_FORMAT, length)

    def test_an_oversize_frame_ends_the_stream_when_it_may_not_be_discarded(
        self,
    ) -> None:
        reader, frames = _frames()
        reader.feed(self._header(MAX_MESSAGE_SIZE + 1))
        (arrival,) = _arrivals(frames, discard=False)
        assert arrival == Oversize(seq=1, length=MAX_MESSAGE_SIZE + 1, discarding=False)

    def test_a_frame_over_the_cap_ends_the_stream_even_when_discarding_is_allowed(
        self,
    ) -> None:
        reader, frames = _frames()
        reader.feed(self._header(DISCARD_CAP_BYTES + 1))
        (arrival,) = _arrivals(frames, discard=True)
        assert isinstance(arrival, Oversize)
        assert arrival.discarding is False

    def test_a_discarded_body_is_dropped_as_it_arrives_and_the_next_frame_reads(
        self,
    ) -> None:
        reader, frames = _frames()
        length = MAX_MESSAGE_SIZE + 10
        reader.feed(self._header(length) + b"x" * 100)
        (arrival,) = _arrivals(frames, discard=True)
        assert arrival == Oversize(seq=1, length=length, discarding=True)
        assert reader.buffer_size == 0
        reader.feed(b"x" * (length - 100 - 1))
        assert _arrivals(frames, discard=True) == []
        reader.feed(b"x" + encode_message(PingMessage(), seq=2))
        (after,) = _arrivals(frames, discard=True)
        assert isinstance(after, Numbered)
        assert frames.admit(after.seq)

    def test_the_header_size_is_not_part_of_the_body(self) -> None:
        reader, frames = _frames()
        reader.feed(self._header(MAX_MESSAGE_SIZE + 1) + b"x" * MAX_MESSAGE_SIZE)
        _arrivals(frames, discard=True)
        reader.feed(b"x")
        _arrivals(frames, discard=True)
        assert reader.buffer_size == 0
        assert reader.declared_length() is None
        assert HEADER_SIZE == 4
