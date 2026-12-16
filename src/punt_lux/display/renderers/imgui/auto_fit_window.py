"""AutoFitWindow — whether the window being painted sizes itself to its content."""

from __future__ import annotations

from typing import final

from imgui_bundle import imgui

__all__ = ["AutoFitWindow"]

_AUTO_RESIZE = int(imgui.WindowFlags_.always_auto_resize.value)


@final
class AutoFitWindow:
    """The window under the cursor, asked whether it wraps its content.

    A widget that stretches to the available width has no width of its own, so in
    such a window it would hold the window as wide as it already is and never let
    it shrink. Such a widget sizes to its content there instead.
    """

    __slots__ = ()

    @staticmethod
    def is_painting() -> bool:
        """Return whether the current window, or the frame holding it, auto-sizes."""
        window = imgui.internal.get_current_window()
        return bool(window.root_window.flags & _AUTO_RESIZE)
