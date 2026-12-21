"""The vertical space a markdown block keeps from the elements around it."""

from __future__ import annotations

from typing import Self

from imgui_bundle import imgui

__all__ = ["MarkdownGap"]


class MarkdownGap:
    """Space a markdown block one paragraph gap from its neighbours.

    rich_md spaces the paragraphs inside a block; this gives the block the same
    rhythm against the text, buttons and tables beside it in a frame.
    """

    PARAGRAPH_LINES = 0.6

    def __new__(cls) -> Self:
        return super().__new__(cls)

    def above(self) -> None:
        """Leave a gap unless the block opens its frame."""
        if imgui.get_cursor_pos_y() > imgui.get_cursor_start_pos().y:
            self._skip()

    def below(self) -> None:
        """Leave a gap before whatever follows the block."""
        self._skip()

    def _skip(self) -> None:
        imgui.dummy(
            imgui.ImVec2(0.0, imgui.get_text_line_height() * self.PARAGRAPH_LINES)
        )
