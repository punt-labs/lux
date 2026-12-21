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

    A page of prose, a table or a code block asks for a page width; a note of a
    few short lines asks only for what it needs.
    """

    _content: str
    __slots__ = ("_content",)

    PREFERRED_EMS: ClassVar[float] = 44.0
    NOTE_MIN_EMS: ClassVar[float] = 24.0
    # Average glyph width of the body face, in ems.
    _GLYPH_EMS: ClassVar[float] = 0.55
    # A line that opens a table row or a code fence needs the whole page width.
    _WIDE_MARKERS: ClassVar[tuple[str, ...]] = ("|", "```", "$$", "<details")

    def __new__(cls, content: str) -> Self:
        self = super().__new__(cls)
        self._content = content
        return self

    @property
    def ems(self) -> float:
        """Return the reserved width in ems of the body font."""
        if self._needs_page:
            return self.PREFERRED_EMS
        return min(self.PREFERRED_EMS, max(self.NOTE_MIN_EMS, self._longest_line_ems))

    @property
    def _needs_page(self) -> bool:
        """Report whether the text holds a table, code block, formula or fold."""
        return any(marker in self._content for marker in self._WIDE_MARKERS)

    @property
    def _longest_line_ems(self) -> float:
        """Return the width of the longest source line, in ems."""
        widest = max(map(len, self._content.splitlines()), default=0)
        return widest * self._GLYPH_EMS

    def reserve(self) -> None:
        """Ask the window being built for the preferred width, if it is fitting."""
        if LiveContext().is_fitting_content:
            imgui.dummy(ImVec2(imgui.get_font_size() * self.ems, 0.0))
