"""LoadedFace -- one typeface in ImGui's atlas, and what is done with it whole."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from imgui_bundle import imgui

if TYPE_CHECKING:
    from imgui_bundle import rich_md

__all__ = ["LoadedFace"]


@dataclass(frozen=True, slots=True)
class LoadedFace:
    """The four fonts of one typeface, which live and go together."""

    regular: imgui.ImFont
    bold: imgui.ImFont
    italic: imgui.ImFont
    bold_italic: imgui.ImFont

    def lend_to(self, font: rich_md.MarkdownFontOptions) -> None:
        """Have markdown draw in these fonts; it must stop before :meth:`release`."""
        font.regular_font = self.regular
        font.bold_font = self.bold
        font.italic_font = self.italic
        font.bold_italic_font = self.bold_italic

    def release(self) -> None:
        """Take the fonts out of the atlas; none may be ImGui's default by now."""
        atlas = imgui.get_io().fonts
        for font in (self.regular, self.bold, self.italic, self.bold_italic):
            atlas.remove_font(font)
