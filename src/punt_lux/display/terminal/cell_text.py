"""CellText -- glyphs from the font, each held to its own cell.

A fallback face draws symbols at its own width. Printing a run in one call
would move everything after such a glyph off the grid.
"""

from __future__ import annotations

import unicodedata
from typing import TYPE_CHECKING, Self

from imgui_bundle import ImVec2, imgui

if TYPE_CHECKING:
    from punt_lux.display.terminal.model import Run

__all__ = ["CellText"]

_SLACK = 0.01  # px; float error in a glyph that fits exactly


class CellText:
    """Write runs into cells of one width."""

    _cell_w: float
    __slots__ = ("_cell_w",)

    def __new__(cls, cell_w: float) -> Self:
        self = super().__new__(cls)
        self._cell_w = cell_w
        return self

    def draw(self, dl: imgui.ImDrawList, at: ImVec2, ink: int, run: Run) -> None:
        """Draw the text of ``run`` with its first cell at ``at``.

        ASCII is the monospace face's own, and a wide glyph owns two cells and
        ends its run, so both print in one call.
        """
        if run.wide or run.text.isascii():
            dl.add_text(at, ink, run.text)
        elif len(run.text) != run.ncells:  # a cluster: one glyph to the eye
            # ImGui shapes nothing, so compose what has a single code point
            self._fit(dl, at, ink, unicodedata.normalize("NFC", run.text))
        else:
            for index, glyph in enumerate(run.text):
                left = ImVec2(at.x + index * self._cell_w, at.y)
                self._fit(dl, left, ink, glyph)

    def _fit(self, dl: imgui.ImDrawList, at: ImVec2, ink: int, text: str) -> None:
        """Draw ``text`` in one cell, shrunk when its first glyph is wider."""
        font, size = imgui.get_font(), imgui.get_font_size()
        glyph = font.get_font_baked(size).find_glyph(ord(text[0]))
        left = min(0.0, glyph.x0)  # ink may start before the pen and run past it
        extent = max(glyph.advance_x, glyph.x1) - left
        if extent <= self._cell_w + _SLACK:
            dl.add_text(at, ink, text)
            return
        scale = self._cell_w / extent
        centred = ImVec2(at.x - left * scale, at.y + size * (1 - scale) / 2)
        dl.add_text(font, size * scale, centred, ink, text)
