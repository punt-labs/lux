"""The line width a markdown block asks for while its frame is sizing to content."""

from __future__ import annotations

from typing import ClassVar, Self, final

from imgui_bundle import imgui
from imgui_bundle.imgui import ImVec2

from punt_lux.display.live_context import LiveContext
from punt_lux.display.markdown_extent import MarkdownExtent

__all__ = ["MarkdownWidth"]


@final
class MarkdownWidth:
    """Reserve a readable line width in a window that fits its content.

    Wrapped text has no width of its own: in a window that sizes to content it
    wraps at whatever width the window has, so the window shrinks to its minimum
    and a table breaks inside words. A frame the user has sized is left alone.

    A block asks for the widest thing it has to draw, from a floor up to the page
    width: a long paragraph reaches the page and wraps, a small table asks only
    for its columns.
    """

    _ems: float
    __slots__ = ("_ems",)

    PREFERRED_EMS: ClassVar[float] = 44.0
    # A document adds its contents panel beside the page.
    DOCUMENT_EMS: ClassVar[float] = 64.0
    # The least any block asks for, so a one-word note is not a sliver.
    NOTE_MIN_EMS: ClassVar[float] = 10.0

    def __new__(cls, content: str, *, has_contents: bool = False) -> Self:
        self = super().__new__(cls)
        wanted = MarkdownExtent.of(content)
        self._ems = (
            cls.DOCUMENT_EMS
            if has_contents
            else min(cls.PREFERRED_EMS, max(cls.NOTE_MIN_EMS, wanted))
        )
        return self

    @property
    def ems(self) -> float:
        """Return the reserved width in ems of the body font."""
        return self._ems

    def reserve(self) -> None:
        """Ask the window being built for the preferred width, if it is fitting."""
        if LiveContext().is_fitting_content:
            imgui.dummy(ImVec2(imgui.get_font_size() * self._ems, 0.0))
