"""Local placement facts supplied by the Hub, never by a request body."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from punt_lux.wire.model.frame_generation import FrameGeneration
    from punt_lux.wire.model.scope import Scope


@dataclass(frozen=True, slots=True)
class PlacedFrame:
    """A frame lifetime and its visibility in the caller's Room."""

    frame_id: str
    generation: FrameGeneration
    minimized: bool


@dataclass(frozen=True, slots=True)
class RoomAccess:
    """Atomic local grant. Renew revision on every move, even a return."""

    revision: str
    frames: tuple[PlacedFrame, ...]


class RoomAuthority(Protocol):
    """Resolve both reader and output placement from trusted local state."""

    def snapshot(self, scope: Scope) -> RoomAccess | None:
        """Return an immutable grant or None when unplaced or uncertain.

        Read synchronously under the Hub store lock. The revision must never
        repeat after a reader, frame or session leaves and returns.
        """
        ...


class Unplaced:
    """Deny Room reads before a placement authority is installed."""

    __slots__ = ()

    def snapshot(self, scope: Scope) -> None:
        """No trusted placement exists."""
        del scope


UNPLACED = Unplaced()
