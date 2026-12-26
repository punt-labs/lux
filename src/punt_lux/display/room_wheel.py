"""RoomWheel -- the mouse wheel's movement, counted in whole notches."""

from __future__ import annotations

import math
from typing import ClassVar, Self, final

__all__ = ["RoomWheel"]


@final
class RoomWheel:
    """Add up wheel movement until it makes a notch.

    A touchpad sends many small fractions. The part of a notch not yet used is
    dropped when the direction reverses or the caller resets.
    """

    _SLACK: ClassVar[float] = 1e-6  # ten tenths must make one

    _part: float
    __slots__ = ("_part",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._part = 0.0
        return self

    def turn(self, delta: float) -> int:
        """Return the whole notches ``delta`` completes, positive for wheel up."""
        if delta * self._part < 0:
            self._part = 0.0
        self._part += delta
        notches = int(self._part + math.copysign(self._SLACK, self._part))
        self._part -= notches
        return notches

    def reset(self) -> None:
        """Drop the part of a notch held."""
        self._part = 0.0
