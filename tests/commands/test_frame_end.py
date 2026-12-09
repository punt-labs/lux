"""Tests for the frame_end command: one request, one typed result, one envelope."""

from __future__ import annotations

import asyncio

from punt_lux.commands import Ctx, FrameOps
from punt_lux.commands._frame_request import FrameRequest
from punt_lux.commands.frame_end import frame_end
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.operations import OpError, Scope
from punt_lux.wire.operations.frame_end import FrameEndResult

from ._family_stubs import StubFrameOps

_WHO = ClientIdentity(kind="cli", name="test")
_SCOPE = Scope.in_process(ConnectionId("test-conn"))


def _request(ops: StubFrameOps) -> FrameRequest:
    ctx: Ctx[FrameOps] = Ctx(ops=ops, identity=_WHO)
    return FrameRequest(ctx, "board", _SCOPE)


def test_execute_returns_the_typed_result() -> None:
    result = FrameEndResult(frame_id="board", outcome="removed")
    ops = StubFrameOps(end_result=result)

    assert asyncio.run(frame_end.execute(_request(ops))) == result


def test_execute_routes_the_callers_own_scope() -> None:
    ops = StubFrameOps(end_result=FrameEndResult(frame_id="board", outcome="removed"))
    asyncio.run(frame_end.execute(_request(ops)))
    assert ops.last_call == {"frame_id": "board", "op": "end", "scope": _SCOPE}


def test_a_removed_frame_renders_its_result_as_json() -> None:
    ops = StubFrameOps(end_result=FrameEndResult(frame_id="board", outcome="removed"))

    result = asyncio.run(frame_end(_request(ops)))

    assert (result.error, result.text, result.json_data) == (
        False,
        "ended:board",
        {"kind": "ok", "frame_id": "board", "outcome": "removed"},
    )


def test_an_asked_owner_renders_as_asked() -> None:
    ops = StubFrameOps(
        end_result=FrameEndResult(frame_id="board", outcome="owner_asked")
    )

    result = asyncio.run(frame_end(_request(ops)))

    assert result.text == "asked-owner:board"


def test_a_refusal_renders_as_an_error_naming_its_code() -> None:
    refusal = OpError(code="rejected", reason="the frame is not endable")
    ops = StubFrameOps(end_result=refusal)

    result = asyncio.run(frame_end(_request(ops)))

    assert (result.error, result.exit_code) == (True, 1)
    assert result.failure_code == "rejected"
