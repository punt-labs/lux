"""PanelPlacement -- where the World panel sits, kept wholly on screen.

``imgui`` is typed ``Any``: imgui_bundle ships no type stubs.
"""

from __future__ import annotations

from typing import Any, Self, final

from punt_lux.display.dock_bar import DockBar

__all__ = ["PanelPlacement"]


@final
class PanelPlacement:
    """Hold a panel at the click that opened it, until the user drags it.

    The panel stays between the menu bar and the dock bar at whatever size it
    has grown to. Once dragged it is the user's, and stays where it was put.
    """

    _window: str
    _anchor: tuple[float, float]
    _size: tuple[float, float]
    _is_held: bool
    __slots__ = ("_anchor", "_is_held", "_size", "_window")

    def __new__(cls, window: str, width: float) -> Self:
        self = super().__new__(cls)
        self._window = window
        self._anchor = (0.0, 0.0)
        self._size = (width, 0.0)
        self._is_held = False
        return self

    def open_at(self, anchor: tuple[float, float]) -> None:
        """Hold the panel at ``anchor``, where the user clicked."""
        self._anchor = anchor
        self._is_held = True

    def place(self, imgui: Any) -> None:
        """Set the next window's position while the panel is still held."""
        moving = imgui.get_current_context().moving_window
        if (
            moving is not None
            and moving.name == self._window
            and imgui.is_mouse_dragging(imgui.MouseButton_.left)
        ):
            self._is_held = False
        if not self._is_held:
            return
        viewport = imgui.get_main_viewport()
        area = DockBar.area_above(viewport)
        left, top = area.x, area.y
        right, bottom = left + area.width, top + area.height
        (x, y), (width, height) = self._anchor, self._size
        imgui.set_next_window_pos(
            (max(left, min(x, right - width)), max(top, min(y, bottom - height))),
            imgui.Cond_.always.value,
        )

    def measure(self, imgui: Any) -> None:
        """Remember the current window's size; call inside the panel."""
        size = imgui.get_window_size()
        self._size = (size.x, size.y)
