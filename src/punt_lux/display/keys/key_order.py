"""KeyOrder -- keep a modifier change out of the frame of an earlier key press.

ImGui reads the modifiers as they stand when a frame is drawn, and splits its
queued input between frames only when one key changes twice. A chord let go
within one frame then reads as its bare key, which a terminal types into its
shell. A key of no meaning, pressed and released ahead of the modifier, makes
ImGui split there, so each press is read with the modifiers it was struck with.
"""

from __future__ import annotations

from typing import Self, final

from imgui_bundle import imgui

__all__ = ["KeyOrder"]

_GLFW_MODIFIERS = range(340, 348)  # left Shift to right Super
_GLFW_RELEASE = 0
_SPLIT = imgui.Key.app_back


@final
class KeyOrder:
    """Watch GLFW's key events, in order, ahead of ImGui's backend."""

    _is_press_unsplit: bool
    __slots__ = ("_is_press_unsplit",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._is_press_unsplit = False
        return self

    def observe(self, key: int, action: int) -> None:
        """Note one GLFW key event before the backend queues it for ImGui."""
        if key not in _GLFW_MODIFIERS:
            self._is_press_unsplit |= action != _GLFW_RELEASE
        elif self._is_press_unsplit:
            io = imgui.get_io()
            for down in (True, False):
                io.add_key_event(_SPLIT, down)
            self._is_press_unsplit = False
