"""A physical keyboard as GLFW and ImGui's backend deliver it to a frame."""

from __future__ import annotations

from typing import Self, final

from imgui_bundle import imgui

from punt_lux.display.keys.key_order import KeyOrder

_PRESS, _RELEASE = 1, 0
_KEYS: dict[str, tuple[int, tuple[imgui.Key, ...]]] = {
    "ctrl": (341, (imgui.Key.left_ctrl, imgui.Key.mod_ctrl)),
    "shift": (340, (imgui.Key.left_shift, imgui.Key.mod_shift)),
    "space": (32, (imgui.Key.space,)),
    "enter": (257, (imgui.Key.enter,)),
    "left": (263, (imgui.Key.left_arrow,)),
    "right": (262, (imgui.Key.right_arrow,)),
}


@final
class GlfwKeyboard:
    """Queue key events between frames, each seen by KeyOrder first."""

    _order: KeyOrder
    __slots__ = ("_order",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._order = KeyOrder()
        return self

    def send(self, events: str) -> None:
        """Queue ``events``, such as ``+ctrl +space -ctrl``, all before one frame."""
        io = imgui.get_io()
        for event in events.split():
            down = event[0] == "+"
            code, keys = _KEYS[event[1:]]
            self._order.observe(code, _PRESS if down else _RELEASE)
            for key in keys:
                io.add_key_event(key, down)
