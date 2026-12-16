"""LogPalette — the text colour of each log level."""

from __future__ import annotations

from typing import Self, final

from imgui_bundle import imgui

from punt_lux.wire.model.elements.log_line import LogLevel

__all__ = ["LogPalette"]


@final
class LogPalette:
    """Map a log level to the colour its lines are drawn in.

    ``info`` is the theme's own text colour so ordinary lines look like every
    other text; the other levels stand out from it.
    """

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    @staticmethod
    def color(level: LogLevel) -> imgui.ImVec4:
        """Return the text colour for ``level``."""
        match level:
            case "error":
                return imgui.ImVec4(1.0, 0.35, 0.35, 1.0)
            case "warning":
                return imgui.ImVec4(1.0, 0.75, 0.25, 1.0)
            case "debug":
                return imgui.ImVec4(0.55, 0.55, 0.6, 1.0)
            case "info":
                return imgui.get_style_color_vec4(imgui.Col_.text)
