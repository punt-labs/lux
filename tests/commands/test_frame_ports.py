"""FrameOps -- the Protocol every frame_remove implementer satisfies structurally."""

from __future__ import annotations

from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.operations import Ok, OpError, Scope
from punt_lux.wire.operations.frame_end import FrameEndResult
from punt_lux.wire.ops.frame import FrameOps


class _Implementer:
    """Satisfies ``FrameOps`` by shape alone -- no explicit inheritance."""

    def remove_frame(self, frame_id: str, *, scope: Scope) -> Ok:
        del frame_id, scope
        return Ok()

    def end_frame(self, frame_id: str, *, scope: Scope) -> FrameEndResult | OpError:
        del scope
        return FrameEndResult(frame_id=frame_id, outcome="removed")

    def show_outcome(
        self, nonce: str, number: int, *, scope: Scope
    ) -> dict[str, object] | OpError:
        del nonce, number, scope
        return {"outcome": "unknown"}


def test_a_matching_shape_satisfies_the_protocol_structurally() -> None:
    assert isinstance(_Implementer(), FrameOps)


def test_an_object_missing_remove_frame_does_not_satisfy_it() -> None:
    assert not isinstance(object(), FrameOps)


def test_remove_frame_takes_a_plain_frame_id_not_a_value_object() -> None:
    # The public Protocol takes a caller-facing string,
    # never the internal FrameTarget bundle -- proving it can be called with
    # a bare frame_id + scope, matching every sibling Ops Protocol's shape.
    result = _Implementer().remove_frame(
        "board", scope=Scope.in_process(ConnectionId("c1"))
    )
    assert result == Ok()


def test_an_object_with_only_the_retired_close_frame_name_does_not_satisfy_it() -> None:
    """Keep the retired name out of the public port."""

    class _OldNamedImplementer:
        def close_frame(self, frame_id: str, *, scope: Scope) -> Ok:
            del frame_id, scope
            return Ok()

    assert not isinstance(_OldNamedImplementer(), FrameOps)


def test_an_object_with_only_remove_frame_does_not_satisfy_it() -> None:
    """End is part of the port: a surface that cannot end a frame is not a FrameOps."""

    class _RemoveOnly:
        def remove_frame(self, frame_id: str, *, scope: Scope) -> Ok:
            del frame_id, scope
            return Ok()

    assert not isinstance(_RemoveOnly(), FrameOps)
