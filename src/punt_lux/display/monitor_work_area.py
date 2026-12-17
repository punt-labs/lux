"""The usable area of a monitor, measured before any window exists."""

from __future__ import annotations

import ctypes
import ctypes.util
import importlib.util
import logging
from pathlib import Path
from typing import Self, final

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
        """Measure the primary monitor through the libglfw the renderer bundles."""
        try:
            glfw = cls._glfw()
            glfw.glfwGetPrimaryMonitor.restype = ctypes.c_void_p
            monitor = glfw.glfwGetPrimaryMonitor()
            return cls._read(glfw, monitor) if monitor else cls.unknown()
        except (OSError, AttributeError):
            logger.warning("monitor work area unavailable", exc_info=True)
            return cls.unknown()

    @classmethod
    def all_monitors(cls) -> tuple[Self, ...]:
        """Measure every attached monitor; empty when none can be measured."""
        try:
            glfw = cls._glfw()
            count = ctypes.c_int()
            glfw.glfwGetMonitors.restype = ctypes.POINTER(ctypes.c_void_p)
            monitors = glfw.glfwGetMonitors(ctypes.byref(count))
            return tuple(cls._read(glfw, monitors[i]) for i in range(count.value))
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

    @classmethod
    def _glfw(cls) -> ctypes.CDLL:
        """Return libglfw, initialised.

        Window creation reads the size, so this runs before the window exists
        and cannot use the renderer's own handles. ``glfwInit`` is idempotent
        and its pair, ``glfwTerminate``, is never called: while the window is
        open it would destroy it.
        """
        glfw = ctypes.CDLL(cls._library_path())
        if not glfw.glfwInit():
            raise OSError("glfwInit failed")
        return glfw

    @classmethod
    def _read(cls, glfw: ctypes.CDLL, monitor: int) -> Self:
        x, y, width, height = (ctypes.c_int() for _ in range(4))
        glfw.glfwGetMonitorWorkarea.argtypes = [ctypes.c_void_p] + [
            ctypes.POINTER(ctypes.c_int)
        ] * 4
        glfw.glfwGetMonitorWorkarea(
            ctypes.c_void_p(monitor),
            ctypes.byref(x),
            ctypes.byref(y),
            ctypes.byref(width),
            ctypes.byref(height),
        )
        return cls(width.value, height.value, x.value, y.value)

    @staticmethod
    def _library_path() -> str:
        """Return the bundled libglfw the renderer loads, else the system's."""
        spec = importlib.util.find_spec("imgui_bundle")
        roots = spec.submodule_search_locations if spec else None
        bundled = sorted(p for root in roots or () for p in Path(root).glob("libglfw*"))
        return str(bundled[0]) if bundled else ctypes.util.find_library("glfw") or ""
