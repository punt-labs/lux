"""AcceptedMessage and RejectedMessage: a numbered frame's answer."""

from __future__ import annotations

import pytest

from punt_lux.wire.model import (
    AcceptedMessage,
    FrameReader,
    PingMessage,
    RejectedMessage,
    encode_message,
    message_from_dict,
    message_to_dict,
)


class TestAcceptedMessage:
    def test_round_trips_through_the_registry(self) -> None:
        original = AcceptedMessage(seq=7)
        assert message_from_dict(message_to_dict(original)) == original

    def test_wire_form_is_type_and_seq(self) -> None:
        assert AcceptedMessage(seq=3).to_dict() == {"type": "accepted", "seq": 3}

    @pytest.mark.parametrize("seq", [None, "3", 1.5, True])
    def test_rejects_a_seq_that_is_not_an_integer(self, seq: object) -> None:
        with pytest.raises(ValueError, match="seq"):
            AcceptedMessage.from_dict({"type": "accepted", "seq": seq})


class TestRejectedMessage:
    @pytest.mark.parametrize(
        "reason", ["too_large", "undecodable", "protocol_version", "out_of_order"]
    )
    def test_round_trips_every_reason(self, reason: str) -> None:
        wire = {"type": "rejected", "seq": 2, "reason": reason}
        decoded = message_from_dict(wire)
        assert isinstance(decoded, RejectedMessage)
        assert message_to_dict(decoded) == wire

    def test_rejects_an_unknown_reason(self) -> None:
        with pytest.raises(ValueError, match="reason"):
            RejectedMessage.from_dict({"type": "rejected", "seq": 2, "reason": "nope"})


class TestNumberedFrames:
    def test_encode_message_adds_seq_beside_the_message_fields(self) -> None:
        reader = FrameReader()
        reader.feed(encode_message(PingMessage(ts=1.0), seq=5))
        assert reader.drain() == [{"type": "ping", "ts": 1.0, "seq": 5}]

    def test_an_unnumbered_frame_carries_no_seq(self) -> None:
        reader = FrameReader()
        reader.feed(encode_message(PingMessage(ts=1.0)))
        assert reader.drain() == [{"type": "ping", "ts": 1.0}]
