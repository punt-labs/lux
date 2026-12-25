"""LogPalette — the text colour of each log level."""

from __future__ import annotations

from typing import Self, final

from imgui_bundle import imgui

from punt_lux.display.theme.worn_palette import WornPalette
from punt_lux.wire.model.elements.log_line import LogLevel

__all__ = ["LogPalette"]


@final
class LogPalette:
    """Map a log level to the colour its lines are drawn in.

    ``info`` is the theme's own text colour so ordinary lines look like every
    other text; the other levels take the theme's dim, warning and error.
    """

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    @staticmethod
    def color(level: LogLevel) -> imgui.ImVec4:
        """Return the text colour for ``level``."""
        palette = WornPalette.current()
        match level:
            case "error":
                colour = palette.error
            case "warning":
                colour = palette.warning
            case "debug":
                colour = palette.dim
            case "info":
                return imgui.get_style_color_vec4(imgui.Col_.text)
        return imgui.ImVec4(*colour.as_tuple())
