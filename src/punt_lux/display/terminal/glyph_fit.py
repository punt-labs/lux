"""GlyphFits -- which glyphs may share a draw call, and how to draw the rest.

A fallback face draws symbols at its own width, and printing a run in one call
would move everything after such a glyph off the grid. Printing every glyph
apart is uneven and slow instead: ImGui starts each call on a whole pixel. So
glyphs that advance one cell are printed together, and only the others apart.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from typing import TYPE_CHECKING, Self

from imgui_bundle import ImVec2, imgui

if TYPE_CHECKING:
    from collections.abc import Iterator

    from punt_lux.display.terminal.model import Run

__all__ = ["GlyphFit", "GlyphFits"]

_SLACK = 0.01  # px; float error in a glyph that fits exactly


@dataclass(frozen=True, slots=True)
class GlyphFit:
    """How one glyph sits in one cell at one font size."""

    advances_a_cell: bool  # and its ink stays in it: it can share a call
    scale: float = 1.0  # below 1.0 when the ink is wider than the cell
    left: float = 0.0  # where ink starts, when that is before the pen

    @classmethod
    def measure(cls, glyph: str, size: float, cell_w: float) -> Self:
        face = imgui.get_font().get_font_baked(size).find_glyph(ord(glyph))
        left = min(0.0, face.x0)  # ink may start before the pen and run past it
        extent = max(face.advance_x, face.x1) - left
        if extent > cell_w + _SLACK:
            return cls(advances_a_cell=False, scale=cell_w / extent, left=left)
        return cls(advances_a_cell=abs(face.advance_x - cell_w) <= _SLACK)

    def draw(self, dl: imgui.ImDrawList, at: ImVec2, ink: int, text: str) -> None:
        """Draw ``text`` in the cell at ``at``, shrunk when this glyph is wider."""
        if self.scale == 1.0:
            dl.add_text(at, ink, text)
            return
        size = imgui.get_font_size()
        x, y = at.x - self.left * self.scale, at.y + size * (1 - self.scale) / 2
        dl.add_text(imgui.get_font(), size * self.scale, ImVec2(x, y), ink, text)


_SHARED = GlyphFit(advances_a_cell=True)


class GlyphFits:
    """Measure each glyph once per font size and cell width."""

    _fits: dict[tuple[str, float, float], GlyphFit]
    __slots__ = ("_fits",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._fits = {}
        return self

    def of(self, glyph: str, size: float, cell_w: float) -> GlyphFit:
        key = (glyph, size, cell_w)
        if (fit := self._fits.get(key)) is None:
            fit = self._fits[key] = GlyphFit.measure(glyph, size, cell_w)
        return fit

    def pieces(self, run: Run, cell_w: float) -> Iterator[tuple[int, str, GlyphFit]]:
        """Split ``run`` into what each draw call takes.

        Each piece is its first cell, its text and how to draw it. ASCII is the
        monospace face's own, so it is never measured; a wide glyph owns two
        cells and ends its run. Both share one call.
        """
        if run.wide or run.text.isascii():
            yield 0, run.text, _SHARED
        elif len(run.text) != run.ncells:  # a cluster: one glyph to the eye
            # ImGui shapes nothing, so compose what has a single code point
            text = unicodedata.normalize("NFC", run.text)
            yield 0, text, self.of(text[0], imgui.get_font_size(), cell_w)
        else:
            yield from self._stretches(run.text, imgui.get_font_size(), cell_w)

    def _stretches(
        self, text: str, size: float, cell_w: float
    ) -> Iterator[tuple[int, str, GlyphFit]]:
        """Split ``text``, a glyph per cell, around the glyphs that draw apart."""
        start = 0
        for index, glyph in enumerate(text):
            if glyph.isascii():
                continue
            fit = self.of(glyph, size, cell_w)
            if fit.advances_a_cell:
                continue
            if start < index:
                yield start, text[start:index], _SHARED
            yield index, glyph, fit
            start = index + 1
        if start < len(text):
            yield start, text[start:], _SHARED
