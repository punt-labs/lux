"""GlyphFits -- how each glyph sits in a cell, measured once.

A fallback face draws symbols at its own width. A glyph wider than its cell is
shrunk onto the baseline of the text beside it.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import floor
from typing import Self

from imgui_bundle import ImVec2, imgui

__all__ = ["GlyphFit", "GlyphFits"]

_SLACK = 0.01  # px; float error in a glyph that fits exactly


@dataclass(frozen=True, slots=True)
class GlyphFit:
    """How one glyph sits in one cell at one font size."""

    advances_a_cell: bool  # and it can share a call
    scale: float = 1.0  # below 1.0 when the ink is wider than the cell
    left: float = 0.0  # where ink starts, when that is before the pen

    @classmethod
    def measure(cls, glyph: str, size: float, cell_w: float) -> Self:
        face = imgui.get_font().get_font_baked(size).find_glyph(ord(glyph))
        left = min(0.0, face.x0)  # ink may start before the pen and run past it
        width = cls._width_to_fit(glyph, face)
        if width > cell_w + _SLACK:
            return cls(advances_a_cell=False, scale=cell_w / width, left=left)
        return cls(advances_a_cell=abs(face.advance_x - cell_w) <= _SLACK)

    @staticmethod
    def _width_to_fit(glyph: str, face: imgui.ImFontGlyph) -> float:
        """Return how much of ``glyph`` has to fit its cell.

        For a letter that is its advance: a slanted one leans out by design, and
        one smaller letter in a word shows. For a symbol it is the ink as well.
        """
        if glyph.isalpha():
            return face.advance_x
        return max(face.advance_x, face.x1) - min(0.0, face.x0)

    def draw(self, dl: imgui.ImDrawList, at: ImVec2, ink: int, text: str) -> None:
        """Draw ``text`` in the cell at ``at``, shrunk when this glyph is wider."""
        if self.scale >= 1.0:
            dl.add_text(at, ink, text)
            return
        font, size = imgui.get_font(), imgui.get_font_size()
        # the smaller size bakes its own baseline, on a whole pixel of its own
        small = font.get_font_baked(size * self.scale)
        ascent = small.ascent * size * self.scale / small.size
        drop = font.get_font_baked(size).ascent - ascent
        # ImGui cuts a start down to a whole pixel, so round it here
        corner = ImVec2(at.x - self.left * self.scale, floor(at.y + drop + 0.5))
        dl.add_text(font, size * self.scale, corner, ink, text)


class GlyphFits:
    """Measure each glyph once per face, size, cell width and pixel density."""

    _fits: dict[tuple[str, int, float, float, float], GlyphFit]
    __slots__ = ("_fits",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._fits = {}
        return self

    def of(self, glyph: str, size: float, cell_w: float) -> GlyphFit:
        # advances are rounded to device pixels, so a new density is a new fit
        density = imgui.get_io().display_framebuffer_scale.x
        key = (glyph, imgui.get_font().font_id, size, cell_w, density)
        if (fit := self._fits.get(key)) is None:
            fit = self._fits[key] = GlyphFit.measure(glyph, size, cell_w)
        return fit
