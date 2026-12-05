"""Reply envelopes are bounded, discriminated and reject ambiguous JSON."""

from __future__ import annotations

import pytest

from punt_lux.wire.stream.control_fields import ControlError
from punt_lux.wire.stream.replies import FailureReply, Reply, ReplyCodec, SuccessReply


@pytest.mark.parametrize(
    "reply",
    [
        SuccessReply(1, {"channel": 2}),
        FailureReply(2, "invalid", "invalid_request"),
        FailureReply(3, "busy", "rejected", True),
        FailureReply(4, "gone", "not_found"),
        FailureReply(5, "failed after it took effect", "fault", True),
    ],
)
def test_reply_round_trip(reply: Reply) -> None:
    assert ReplyCodec.decode(ReplyCodec.encode(reply)) == reply


@pytest.mark.parametrize(
    "data",
    [
        b"[]",
        b"null",
        b"not json",
        b'{"id":1,"ok":true}',
        b'{"id":true,"ok":false,"error":"bad"}',
        b'{"id":1,"ok":false,"error":"a","error":"b"}',
        b'{"id":1,"ok":true,"result":{"n":NaN}}',
        b'{"id":1,"ok":false,"error":"bad","code":"fault","retryable":"true"}',
        b'{"id":1,"ok":false,"error":"bad","code":"fault","retryable":1}',
        b'{"id":1,"ok":false,"error":"bad","code":"fault","retryable":null}',
        b'{"id":1,"ok":false,"error":"bad","code":"fault","retryable":true,"x":0}',
        b'{"id":1,"ok":false,"error":"bad","code":"nonsense"}',
        b'{"id":1,"ok":false,"error":"bad","code":7}',
        b'{"id":1,"ok":false,"error":"bad","code":null}',
        b"",
        b" " * 16385,
    ],
)
def test_invalid_reply(data: bytes) -> None:
    with pytest.raises(ControlError):
        ReplyCodec.decode(data)


def test_failure_without_retryable_is_permanent() -> None:
    reply = ReplyCodec.decode(b'{"id":1,"ok":false,"error":"bad","code":"rejected"}')
    assert reply == FailureReply(1, "bad", "rejected")


@pytest.mark.parametrize(
    ("data", "retryable"),
    [
        (b'{"id":1,"ok":false,"error":"bad"}', False),
        (b'{"id":1,"ok":false,"error":"bad","retryable":true}', True),
    ],
)
def test_a_failure_from_a_daemon_that_names_no_code_reads_as_a_fault(
    data: bytes, retryable: bool
) -> None:
    assert ReplyCodec.decode(data) == FailureReply(1, "bad", "fault", retryable)
