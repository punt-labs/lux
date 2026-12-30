"""KeyOrder -- keep a modifier change out of the frame of an earlier key press.

ImGui reads the modifiers as they stand when a frame is drawn, and splits its
queued input between frames only when one key changes twice. A chord let go
within one frame then reads as its bare key, which a terminal types into its
shell. A key of no meaning, pressed and released ahead of the modifier, makes
ImGui split there, so each press is read with the modifiers it was struck with.
"""

from __future__ import annotations

import logging
from importlib import import_module
from typing import Any, ClassVar, Self, final

from imgui_bundle import imgui

from punt_lux.display.glfw_window import GlfwWindow

__all__ = ["KeyOrder"]

_GLFW_MODIFIERS = range(340, 348)  # left Shift to right Super
_GLFW_RELEASE = 0
_SPLIT = imgui.Key.app_back

logger = logging.getLogger(__name__)


@final
class KeyOrder:
    """Watch GLFW's key events, in order, ahead of ImGui's backend."""

    # GLFW holds only a callback's address, so each lives as long as the process.
    _callbacks: ClassVar[list[object]] = []

    _is_press_unsplit: bool
    __slots__ = ("_is_press_unsplit",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._is_press_unsplit = False
        return self

    @classmethod
    def watch_window(cls) -> None:
        """Watch the window's keys ahead of the backend, installed by now."""
        # The imgui_bundle stub omits get_glfw_window_address.
        runner: Any = import_module("imgui_bundle.hello_imgui")
        window = GlfwWindow(runner.get_glfw_window_address())
        # A setter from another copy of GLFW can overwrite a different callback.
        if not window.is_current():
            logger.warning("keys not watched: this GLFW does not own the window")
            return
        cls._callbacks.append(window.observe_keys(cls().observe))

    def observe(self, key: int, action: int) -> None:
        """Note one GLFW key event before the backend queues it for ImGui."""
        if key not in _GLFW_MODIFIERS:
            self._is_press_unsplit |= action != _GLFW_RELEASE
        elif self._is_press_unsplit:
            io = imgui.get_io()
            for down in (True, False):
                io.add_key_event(_SPLIT, down)
            self._is_press_unsplit = False
