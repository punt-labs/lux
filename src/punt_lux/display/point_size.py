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
    scale comes on top, from ImGui. The pixels are those of the em, the unit a
    face is drawn in, not of a line of text.
    """

    INTERFACE = (13.0, 10.5)
    TERMINAL = (13.0, 12.0)  # Ghostty's defaults

    def on(self, system: str) -> float:
        """Return the pixels of one em on ``system``, as ``platform`` names it."""
        mac, linux = self.value
        if system == "Darwin":
            return mac
        return linux * _LINUX_PIXELS_PER_INCH / _POINTS_PER_INCH

    @property
    def pixels(self) -> float:
        """The pixels of one em on the platform Lux runs on."""
        return self.on(platform.system())
