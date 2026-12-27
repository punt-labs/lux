"""RoomShare -- how tall a picture is beside what else its window holds."""

from __future__ import annotations

from typing import Self, final

from imgui_bundle import imgui

__all__ = ["RoomShare"]


@final
class RoomShare:
    """Give a picture what the rest of its window leaves, from the last frame.

    The last frame's content holds everything around the picture, what is painted
    after it too, so nothing is painted twice. A window still sizing itself has
    not wrapped that content at its real width, so it is not measured then. A
    window that sizes itself also never takes height from the picture: past the
    screen it scrolls. Only one shorter than it has been does, which is a user
    making it smaller.
    """

    _is_self_sizing: bool
    _tallest: float  # the most height inside the window so far
    __slots__ = ("_is_self_sizing", "_tallest")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._is_self_sizing = False
        self._tallest = 0.0
        return self

    def height(self, last: float, *, natural: float, least: float) -> float:
        """Return the picture's height in the window being built.

        Args:
            last: The height it was painted at.
            natural: The height it opens at.
            least: The height it never goes under.
        """
        window = imgui.internal.get_current_window()
        always = int(imgui.WindowFlags_.always_auto_resize.value)
        is_fitting = window.auto_fit_frames_x > 0 or window.auto_fit_frames_y > 0
        if is_fitting or window.flags & always:
            self._is_self_sizing = True
            return last
        if not window.content_size.y:
            return last
        inner = window.inner_rect.get_height() - 2 * window.window_padding.y
        self._tallest = max(self._tallest, inner)
        is_full = self._is_self_sizing and inner >= self._tallest
        floor = max(natural, least) if is_full else least
        return max(last + inner - window.content_size.y, floor)
