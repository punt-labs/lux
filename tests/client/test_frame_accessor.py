"""FrameAccessor -- remove or end a frame under the scope it was built with."""

from __future__ import annotations

import asyncio

import pytest
from pydantic import ValidationError

from punt_lux.client.frame import FrameAccessor
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.owner_counts import ShowRequestId
from punt_lux.wire.operations import Ok, OpError, Scope
from punt_lux.wire.operations.frame_end import FrameEndResult
from punt_lux.wire.operations.show_outcome import ShowOutcome
from punt_lux.wire.operations.show_outcome_reply import ShowOutcomeReply

_IDENTITY = ClientIdentity(kind="cli", name="frame-accessor-test")
_SCOPE = Scope.in_process(ConnectionId("c1"))


class _RecordingFrameOps:
    """A ``FrameOps``-shaped double that records what it was asked to remove."""

    removed: list[tuple[str, Scope]]
    ended: list[tuple[str, Scope]]
    asked: list[tuple[ShowRequestId, Scope]]

    def list_frames(self, *, scope: Scope) -> OpError:
        raise AssertionError(scope)

    def inspect_frame(self, frame_id: str, *, scope: Scope) -> OpError:
        raise AssertionError((frame_id, scope))

    def __new__(cls) -> _RecordingFrameOps:
        self = super().__new__(cls)
        self.removed = []
        self.ended = []
        self.asked = []
        return self

    def remove_frame(self, frame_id: str, *, scope: Scope) -> Ok:
        self.removed.append((frame_id, scope))
        return Ok()

    def end_frame(self, frame_id: str, *, scope: Scope) -> FrameEndResult:
        self.ended.append((frame_id, scope))
        return FrameEndResult(frame_id=frame_id, outcome="removed")

    def show_outcome(
        self, nonce: str, number: int, *, scope: Scope
    ) -> dict[str, object]:
        self.asked.append((ShowRequestId(nonce=nonce, number=number), scope))
        return ShowOutcome(outcome="dropped").model_dump(mode="json")


def test_remove_passes_the_frame_and_the_scope_it_was_built_with() -> None:
    ops = _RecordingFrameOps()
    accessor = FrameAccessor(ops, _IDENTITY, _SCOPE)

    result = asyncio.run(accessor.remove("f1"))

    assert result == Ok()
    assert ops.removed == [("f1", _SCOPE)]


def test_end_passes_the_frame_and_the_scope_it_was_built_with() -> None:
    ops = _RecordingFrameOps()
    accessor = FrameAccessor(ops, _IDENTITY, _SCOPE)

    result = asyncio.run(accessor.end("f1"))

    assert result == FrameEndResult(frame_id="f1", outcome="removed")
    assert ops.ended == [("f1", _SCOPE)]


def test_show_outcome_passes_the_request_and_the_scope_it_was_built_with() -> None:
    ops = _RecordingFrameOps()
    accessor = FrameAccessor(ops, _IDENTITY, _SCOPE)
    request = ShowRequestId(nonce="n", number=3)

    result = asyncio.run(accessor.show_outcome(request))

    assert result == ShowOutcome(outcome="dropped")
    assert ops.asked == [(request, _SCOPE)]


def test_a_malformed_outcome_body_is_a_validation_error() -> None:
    with pytest.raises(ValidationError):
        ShowOutcomeReply({"outcome": "nonsense"}).read()


def test_a_refusal_passes_through_the_reply_unchanged() -> None:
    refusal = OpError(code="not_found", reason="gone")

    assert ShowOutcomeReply(refusal).read() is refusal
