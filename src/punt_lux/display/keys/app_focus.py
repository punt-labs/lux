"""AppFocus -- whether Lux's window is the one the desktop is typing into.

ImGui cannot say: it flags a lost focus for one frame only, and drops the event
that would report the focus coming back. GLFW keeps the window's own state.
"""

from __future__ import annotations

import ctypes
import logging
from importlib import import_module
from typing import Self, cast, final

from punt_lux.display.glfw_window import GlfwWindow

__all__ = ["AppFocus"]

logger = logging.getLogger(__name__)


@final
class AppFocus:
    """Read the window's focus, once for each painted frame that asks.

    A Display with no window, or whose GLFW library cannot answer for it, counts
    as active: nothing says that typing would go elsewhere.
    """

    __slots__ = ("_is_readable", "_window")

    _is_readable: bool
    _window: GlfwWindow | None  # PY-TS-14 OK: none until the window is open

    def __new__(cls) -> Self:
        """Build a reader that has read nothing yet."""
        self = super().__new__(cls)
        self._is_readable = True
        self._window = None
        return self

    @classmethod
    def shared(cls) -> AppFocus:
        """Return the Display's one reader."""
        return _SHARED

    def is_active(self) -> bool:
        """Return whether the window has the focus. The layout asks each pass."""
        if not self._is_readable:
            return True
        try:
            if self._window is None:
                self._window = self._open()
            return self._window.is_focused()
        except RuntimeError:  # no window is open yet
            return True
        except (OSError, ctypes.ArgumentError):
            self._is_readable = False
            logger.warning(
                "window focus cannot be read; Lux counts as active", exc_info=True
            )
            return True

    @staticmethod
    def _open() -> GlfwWindow:
        """Return the Display's window, from the copy of GLFW that opened it.

        A second copy would answer "not focused" without an error.
        """
        # The imgui_bundle stub omits get_glfw_window_address.
        runner = import_module("imgui_bundle.hello_imgui")
        window = GlfwWindow(cast("int", runner.get_glfw_window_address()))
        if not window.is_current():
            raise OSError("this copy of GLFW does not own the window")
        return window


_SHARED = AppFocus()
