"""PointSize -- the sizes Lux draws text at, in points."""

from __future__ import annotations

import platform
from enum import Enum
from typing import Final, final

__all__ = ["PointSize"]

_POINTS_PER_INCH: Final = 72.0
_LINUX_PIXELS_PER_INCH: Final = 96.0


@final
class PointSize(Enum):
    """The size of one kind of text: its points on macOS, then on Linux.

    A point is 1/72 inch. macOS counts 72 pixels to the inch and Linux 96, so
    the same points are a third more pixels on Linux. A dense screen's own
    scale comes on top, from ImGui.

    The terminal's points name the em, the unit a face is drawn in. The
    interface's name the height of a line, which is what ImGui sizes a face by,
    so its letters are smaller than print of the same points.
    """

    INTERFACE = (13.0, 10.5)
    TERMINAL = (13.0, 12.0)  # Ghostty's defaults

    @staticmethod
    def to_pixels(points: float) -> float:
        """Return ``points`` in the pixels of the platform Lux runs on."""
        return points * PointSize._per_point(platform.system())

    def points_on(self, system: str) -> float:
        """Return this size in points on ``system``, as ``platform`` names it."""
        mac, linux = self.value
        return mac if system == "Darwin" else linux

    def on(self, system: str) -> float:
        """Return the pixels of this size on ``system``."""
        return self.points_on(system) * self._per_point(system)

    @property
    def points(self) -> float:
        """The points of this size on the platform Lux runs on."""
        return self.points_on(platform.system())

    @property
    def pixels(self) -> float:
        """The pixels of this size on the platform Lux runs on."""
        return self.on(platform.system())

    @staticmethod
    def _per_point(system: str) -> float:
        return 1.0 if system == "Darwin" else _LINUX_PIXELS_PER_INCH / _POINTS_PER_INCH
