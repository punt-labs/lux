"""Extent -- a width and a height, of a picture or of the room it is shown in."""

from __future__ import annotations

import dataclasses
from typing import Self, final

__all__ = ["Extent"]


@final
@dataclasses.dataclass(frozen=True, slots=True)
class Extent:
    """A width and a height in pixels; false when either is nothing."""

    width: float
    height: float

    @classmethod
    def unknown(cls) -> Self:
        """Return the extent of a picture whose size cannot be read."""
        return cls(0.0, 0.0)

    def __bool__(self) -> bool:
        return self.width > 0 and self.height > 0

    def fit_scale(self, room: Extent) -> float:
        """Return the scale that shows all of this in ``room``, never enlarged."""
        return min(1.0, room.width / self.width, room.height / self.height)

    def scaled(self, scale: float) -> Extent:
        """Return this extent times ``scale``."""
        return Extent(self.width * scale, self.height * scale)
