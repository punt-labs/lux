"""The line width a markdown block asks for while its frame is sizing to content."""

from __future__ import annotations

from typing import ClassVar, Self, final

from imgui_bundle import imgui
from imgui_bundle.imgui import ImVec2

from punt_lux.display.live_context import LiveContext

__all__ = ["MarkdownWidth"]


@final
class MarkdownWidth:
    """Reserve a readable line width in a window that fits its content.

    Wrapped text has no width of its own: in a window that sizes to content it
    wraps at whatever width the window has, so the window shrinks to its minimum
    and a table breaks inside words. A frame the user has sized is left alone.
    """

    __slots__ = ()

    PREFERRED_EMS: ClassVar[float] = 30.0

    def __new__(cls) -> Self:
        return super().__new__(cls)

    def reserve(self) -> None:
        """Ask the window being built for the preferred width, if it is fitting."""
        if LiveContext().is_fitting_content:
            imgui.dummy(ImVec2(imgui.get_font_size() * self.PREFERRED_EMS, 0.0))
