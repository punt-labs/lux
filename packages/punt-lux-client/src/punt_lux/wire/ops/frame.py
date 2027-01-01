"""Define the operation port used by the frame commands."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from punt_lux.wire.operations import Ok, OpError, Scope
    from punt_lux.wire.operations.frame_end import FrameEndResult
    from punt_lux.wire.operations.room_frames import FrameInspection, RoomFrames

__all__ = ["FrameClientOps", "FrameOps", "FrameReadOps"]


@runtime_checkable
class FrameReadOps(Protocol):
    """Local Room reads available independently of frame management."""

    def list_frames(self, *, scope: Scope) -> RoomFrames | OpError:
        """Read local Room frame summaries."""
        ...

    def inspect_frame(
        self, frame_id: str, *, scope: Scope
    ) -> FrameInspection | OpError:
        """Read the public content of a local Room frame."""
        ...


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

    def show_outcome(
        self, nonce: str, number: int, *, scope: Scope
    ) -> dict[str, object] | OpError:
        """Return what became of the caller's own show (``nonce``, ``number``).

        The JSON body is a ``ShowOutcome``: ``applied`` names the generation it
        installed; ``dropped`` means it was never applied and never will be;
        ``unknown`` means the Hub holds no record and lists the frames it keeps for
        the caller. Reading settles the request, so the answer is given once.
        """
        ...


class FrameClientOps(FrameOps, FrameReadOps, Protocol):
    """All frame operations used by the Python client."""
