"""The size ImGui will give a window as it next begins."""

from __future__ import annotations

from typing import Any, Self, final  # Any: ImGui has no type stubs

__all__ = ["NextSize"]


@final
class NextSize:
    """Foretell a window's size before ``begin``, fitting it to content if it fits."""

    _imgui: Any  # imgui_bundle ships no type stubs
    _window: Any  # imgui.internal.Window
    __slots__ = ("_imgui", "_window")

    def __new__(cls, imgui: Any, window: Any) -> Self:
        self = super().__new__(cls)
        self._imgui = imgui
        self._window = window
        return self

    def measure(self) -> tuple[float, float]:
        """Return the width and height, under the size constraints set for it."""
        window, size = self._window, self._window.size_full
        always = window.flags & self._imgui.WindowFlags_.always_auto_resize.value
        fits_x = bool(always) or window.auto_fit_frames_x > 0
        fits_y = bool(always) or window.auto_fit_frames_y > 0
        if not (fits_x or fits_y):
            return size.x, size.y
        fitted = self._imgui.internal.calc_window_next_auto_fit_size(window)
        width = self._axis(size.x, fitted.x, is_fitting=fits_x)
        return width, self._axis(size.y, fitted.y, is_fitting=fits_y)

    def _axis(self, held: float, fitted: float, *, is_fitting: bool) -> float:
        if not is_fitting:
            return held
        return max(held, fitted) if self._window.auto_fit_only_grows else fitted
