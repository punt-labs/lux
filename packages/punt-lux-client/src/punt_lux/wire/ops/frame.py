"""Define the operation port used by the frame commands."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from punt_lux.wire.operations import Ok, OpError, Scope
    from punt_lux.wire.operations.frame_end import FrameEndResult

__all__ = ["FrameOps"]


@runtime_checkable
class FrameOps(Protocol):
    """The ops surface the frame commands read."""

    def remove_frame(self, frame_id: str, *, scope: Scope) -> Ok | OpError:
        """Remove the caller's own frame's content: tear down its scenes on the Hub."""
        ...

    def end_frame(self, frame_id: str, *, scope: Scope) -> FrameEndResult | OpError:
        """Run the frame's declared end action, as the Display's close button does.

        ``frame_id`` is the caller's own name for a frame it showed, or the Hub's id
        for any frame. A frame whose end action is ``none`` is refused as
        ``rejected`` and an unknown one as ``not_found``.
        """
        ...
