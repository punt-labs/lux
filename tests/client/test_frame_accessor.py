"""FrameAccessor -- remove or end a frame under the scope it was built with."""

from __future__ import annotations

import asyncio

from punt_lux.client.frame import FrameAccessor
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.operations import Ok, Scope
from punt_lux.wire.operations.frame_end import FrameEndResult

_IDENTITY = ClientIdentity(kind="cli", name="frame-accessor-test")
_SCOPE = Scope.in_process(ConnectionId("c1"))


class _RecordingFrameOps:
    """A ``FrameOps``-shaped double that records what it was asked to remove."""

    removed: list[tuple[str, Scope]]
    ended: list[tuple[str, Scope]]

    def __new__(cls) -> _RecordingFrameOps:
        self = super().__new__(cls)
        self.removed = []
        self.ended = []
        return self

    def remove_frame(self, frame_id: str, *, scope: Scope) -> Ok:
        self.removed.append((frame_id, scope))
        return Ok()

    def end_frame(self, frame_id: str, *, scope: Scope) -> FrameEndResult:
        self.ended.append((frame_id, scope))
        return FrameEndResult(frame_id=frame_id, outcome="removed")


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
