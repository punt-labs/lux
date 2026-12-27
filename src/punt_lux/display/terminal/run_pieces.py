"""RunPieces -- split a run into what each draw call takes.

Printing a run in one call would move everything after a wide fallback glyph
off the grid. Printing every glyph apart is uneven and slow instead: ImGui
starts each call on a whole pixel. So glyphs that advance one cell are printed
together, and only the others apart.
"""

from __future__ import annotations

import unicodedata
from typing import TYPE_CHECKING, Self

from imgui_bundle import imgui

from punt_lux.display.terminal.glyph_fit import GlyphFit, GlyphFits

if TYPE_CHECKING:
    from collections.abc import Iterator

    from punt_lux.display.terminal.glyph_fit import CellFit
    from punt_lux.display.terminal.model import Run

__all__ = ["RunPieces"]

_SHARED = GlyphFit(advances_a_cell=True)


class RunPieces:
    """Split runs, each glyph to its own cell."""

    _fits: GlyphFits
    __slots__ = ("_fits",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._fits = GlyphFits()
        return self

    def of(self, run: Run, cell_w: float) -> Iterator[tuple[int, str, CellFit]]:
        """Return each piece of ``run``: first cell, text and how to draw it.

        ASCII is the monospace face's own, so it is never measured; a wide glyph
        owns two cells and ends its run. Both take one call.
        """
        if run.wide or run.text.isascii():
            yield 0, run.text, _SHARED
        elif len(run.text) != run.ncells:  # a cluster: one glyph to the eye
            # ImGui shapes nothing, so compose what has a single code point
            text = unicodedata.normalize("NFC", run.text)
            yield 0, text, self._fits.of(text[0], imgui.get_font_size(), cell_w)
        else:
            yield from self._stretches(run.text, cell_w)

    def _stretches(
        self, text: str, cell_w: float
    ) -> Iterator[tuple[int, str, CellFit]]:
        """Split ``text``, a glyph per cell, around the glyphs that draw apart."""
        size, start = imgui.get_font_size(), 0
        for index, glyph in enumerate(text):
            if glyph.isascii():
                continue
            fit = self._fits.of(glyph, size, cell_w)
            if fit.advances_a_cell:
                continue
            if start < index:
                yield start, text[start:index], _SHARED
            yield index, glyph, fit
            start = index + 1
        if start < len(text):
            yield start, text[start:], _SHARED
