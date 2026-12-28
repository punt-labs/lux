"""Placement -- where the layout puts one frame, and in which mode."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from punt_lux.wire.model.geometry import Rect

__all__ = ["Mode", "Placement"]


class Mode(Enum):
    """How a frame is placed this pass."""

    FREE = "free"
    FREE_AGAIN = "free_again"
    TILED = "tiled"
    FULLSCREEN = "fullscreen"
    FLOATING = "floating"
    HIDDEN = "hidden"
    RETURNING = "returning"


@dataclass(frozen=True, slots=True)
class Placement:
    """A frame's mode and the rect that goes with it.

    ``rect`` is the tile, the whole region (full screen) or the seed rect of a
    floating frame; a free or hidden frame has no rect of the layout's. A frame
    free again may have a corner to open at, and then its rect has no size.
    """

    mode: Mode
    rect: Rect

    @property
    def has_corner(self) -> bool:
        """Return whether there is a corner to open at: the origin is under a bar."""
        return (self.rect.x, self.rect.y) != (0.0, 0.0)

    @classmethod
    def free(cls) -> Placement:
        """Return the placement of a frame no layout places: today's floating."""
        return cls(Mode.FREE, Rect(0.0, 0.0, 0.0, 0.0))

    @classmethod
    def hidden(cls) -> Placement:
        """Return the placement of a frame behind a full-screen one."""
        return cls(Mode.HIDDEN, Rect(0.0, 0.0, 0.0, 0.0))
