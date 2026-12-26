"""The rename request and the two answers a Display can read from it."""

from __future__ import annotations

import pytest

from punt_lux.wire.stream.control import WIRE_VERSION, ControlCodec
from punt_lux.wire.stream.control_fields import ControlError
from punt_lux.wire.stream.rename_request import (
    Renamed,
    RenameRefused,
    RenameRequest,
)
from punt_lux.wire.stream.replies import FailureReply, SuccessReply


def test_rename_needs_wire_version_10() -> None:
    assert WIRE_VERSION == 10


@pytest.mark.parametrize("label", ["deploys", "", "x" * 1024, "a\x1bb"])
def test_a_rename_round_trips(label: str) -> None:
    request = RenameRequest(7, "t0.1", label)
    assert ControlCodec.decode(ControlCodec.encode(request)) == request


def test_a_typed_name_stays_out_of_the_repr() -> None:
    assert "secret" not in repr(RenameRequest(1, "t0.1", "secret"))
    assert "secret" not in repr(Renamed("secret"))


def test_a_name_too_long_to_send_is_refused_before_sending() -> None:
    with pytest.raises(ControlError):
        RenameRequest(1, "t0.1", "x" * 1025)


def test_a_success_reads_as_renamed() -> None:
    answer = RenameRequest(3, "t0.1", "b").answered_by(SuccessReply(3, {"label": "b"}))
    assert answer == Renamed("b")


def test_a_failure_reads_as_refused_with_its_reason() -> None:
    reply = FailureReply(3, "already in use", "rejected")
    answer = RenameRequest(3, "t0.1", "b").answered_by(reply)
    assert answer == RenameRefused("already in use")


@pytest.mark.parametrize(
    "reply",
    [
        SuccessReply(4, {"label": "b"}),
        SuccessReply(3, {}),
        SuccessReply(3, {"label": ""}),
    ],
)
def test_a_reply_that_is_no_answer_is_refused(reply: SuccessReply) -> None:
    with pytest.raises(ControlError):
        RenameRequest(3, "t0.1", "b").answered_by(reply)
