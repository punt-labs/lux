"""The usable area of a monitor, measured before any window exists."""

from __future__ import annotations

import logging
from typing import Self, final

from punt_lux.display.glfw_loader import GlfwLibrary

logger = logging.getLogger(__name__)


@final
class MonitorWorkArea:
    """A monitor's rectangle minus taskbars and docks, in screen units.

    A zero-sized area means the monitor could not be measured; every consumer
    treats it as "no information" and falls back to its own floor.
    """

    __slots__ = ("_height", "_width", "_x", "_y")

    _x: int
    _y: int
    _width: int
    _height: int

    def __new__(cls, width: int, height: int, x: int = 0, y: int = 0) -> Self:
        self = super().__new__(cls)
        self._x = x
        self._y = y
        self._width = width
        self._height = height
        return self

    @classmethod
    def unknown(cls) -> Self:
        """Return the area of a monitor that could not be measured."""
        return cls(0, 0)

    @classmethod
    def primary(cls) -> Self:
        """Measure the primary monitor through the libglfw the renderer loaded."""
        try:
            x, y, width, height = GlfwLibrary().primary_work_area()
            return cls(width, height, x, y)
        except (OSError, AttributeError):
            logger.warning("monitor work area unavailable", exc_info=True)
            return cls.unknown()

    @classmethod
    def all_monitors(cls) -> tuple[Self, ...]:
        """Measure every attached monitor; empty when none can be measured."""
        try:
            return tuple(
                cls(width, height, x, y)
                for x, y, width, height in GlfwLibrary().work_areas()
            )
        except (OSError, AttributeError):
            logger.warning("monitor work areas unavailable", exc_info=True)
            return ()

    @classmethod
    def containing(cls, x: int, y: int) -> Self:
        """Measure the monitor holding the screen point, else the primary."""
        for area in cls.all_monitors():
            if area.contains(x, y):
                return area
        return cls.primary()

    def capped(self, width: int, height: int) -> tuple[int, int]:
        """Return ``(width, height)`` limited to this area (unmeasured: unlimited)."""
        return (
            min(width, self._width) if self._width > 0 else width,
            min(height, self._height) if self._height > 0 else height,
        )

    def inside(self, x: int, y: int, width: int, height: int) -> tuple[int, int]:
        """Return the origin nearest ``(x, y)`` that keeps the window in this area."""
        return (
            max(self._x, min(x, self._x + self._width - width)),
            max(self._y, min(y, self._y + self._height - height)),
        )

    def contains(self, x: int, y: int) -> bool:
        """Return whether the screen point ``(x, y)`` lies inside this area."""
        return (
            self._x <= x < self._x + self._width
            and self._y <= y < self._y + self._height
        )

    @property
    def width(self) -> int:
        """Return the usable width in screen units."""
        return self._width

    @property
    def height(self) -> int:
        """Return the usable height in screen units."""
        return self._height
