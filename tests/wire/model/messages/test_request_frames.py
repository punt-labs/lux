"""The request, reply and refusal frames of the listen leg (DES-107).

The Hub sends a RequestFrame down the leg; the client answers with a ReplyFrame
or a RefusalFrame carrying the same request id. Frames are frozen, and a refusal
code outside the four known ones reads as ``fault`` rather than failing.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from punt_lux.wire.model.messages.listen import ClientFrames, ServerFrames
from punt_lux.wire.model.messages.relay_frames import (
    RefusalFrame,
    ReplyFrame,
    RequestFrame,
)


def test_a_request_frame_parses_as_a_server_frame() -> None:
    frame = RequestFrame(
        request_id="c1a2.7",
        service="terminal",
        operation="new",
        payload={"label": "build"},
    )

    parsed = ServerFrames.validate_json(frame.model_dump_json())

    assert parsed == frame
    assert isinstance(parsed, RequestFrame)


def test_a_reply_frame_parses_as_a_client_frame() -> None:
    frame = ReplyFrame(request_id="c1a2.7", payload={"id": "t3"})

    parsed = ClientFrames.validate_json(frame.model_dump_json())

    assert parsed == frame
    assert isinstance(parsed, ReplyFrame)


def test_a_refusal_frame_parses_as_a_client_frame() -> None:
    frame = RefusalFrame(request_id="c1a2.7", code="not_found", reason="no such id")

    parsed = ClientFrames.validate_json(frame.model_dump_json())

    assert parsed == frame
    assert isinstance(parsed, RefusalFrame)


@pytest.mark.parametrize("code", ["rejected", "invalid_request", "not_found", "fault"])
def test_a_known_refusal_code_is_kept(code: str) -> None:
    assert (
        RefusalFrame.model_validate(
            {"request_id": "c1.1", "code": code, "reason": "r"}
        ).code
        == code
    )


@pytest.mark.parametrize("code", ["exploded", "", ["rejected"], 7, None])
def test_an_unknown_refusal_code_reads_as_fault(code: object) -> None:
    frame = RefusalFrame.model_validate(
        {"request_id": "c1.1", "code": code, "reason": "r"}
    )

    assert frame.code == "fault"


def test_a_frame_that_fails_validation_is_rejected_not_defaulted() -> None:
    with pytest.raises(ValidationError):
        ClientFrames.validate_python({"kind": "reply", "payload": {}})


@pytest.mark.parametrize(
    "frame",
    [
        RequestFrame(request_id="c1.1", service="s", operation="o", payload={}),
        ReplyFrame(request_id="c1.1", payload={}),
        RefusalFrame(request_id="c1.1", code="fault", reason="r"),
    ],
)
def test_the_frames_are_frozen(frame: RequestFrame | ReplyFrame | RefusalFrame) -> None:
    with pytest.raises(ValidationError):
        frame.request_id = "c1.2"


def test_a_refusal_is_not_retryable_unless_it_says_so() -> None:
    plain = RefusalFrame(request_id="c1.1", code="rejected", reason="r")
    retry = RefusalFrame(request_id="c1.1", code="rejected", reason="r", retryable=True)

    assert not plain.retryable
    assert ClientFrames.validate_json(retry.model_dump_json()) == retry


@pytest.mark.parametrize("field", ["request_id", "service", "operation"])
@pytest.mark.parametrize("value", ["", "a\nb", "x" * 65, "has space", "‮"])
def test_a_forged_request_frame_name_is_refused_at_the_boundary(
    field: str, value: str
) -> None:
    fields: dict[str, object] = {
        "request_id": "c1.1",
        "service": "terminal",
        "operation": "ls",
        "payload": {},
    }
    fields[field] = value
    with pytest.raises(ValueError):
        RequestFrame.model_validate(fields)


@pytest.mark.parametrize("value", ["c1a2.7", "terminal", "new", "a_b-c.d:e", "x" * 64])
def test_the_names_the_hub_mints_still_match(value: str) -> None:
    frame = RequestFrame(request_id=value, service=value, operation=value, payload={})
    assert frame.request_id == value


def test_a_forged_reply_request_id_is_refused() -> None:
    with pytest.raises(ValidationError):
        ReplyFrame(request_id="a\nb", payload={})


def test_a_forged_refusal_request_id_is_refused() -> None:
    with pytest.raises(ValidationError):
        RefusalFrame(request_id="a\nb", code="fault", reason="r")


def test_a_request_frame_carries_the_asking_terminal() -> None:
    frame = RequestFrame(request_id="t.1", service="files", operation="o", payload={})

    sent = frame.from_terminal("0a1b2c3d.7").model_dump_json()

    assert RequestFrame.model_validate_json(sent).origin == "0a1b2c3d.7"


def test_a_field_a_reader_does_not_know_is_ignored() -> None:
    """A client built before a field existed must still read the frame."""
    frame = RequestFrame.model_validate(
        {
            "request_id": "t.1",
            "service": "files",
            "operation": "o",
            "payload": {},
            "added_later": "x",
        }
    )

    assert frame.service == "files"
