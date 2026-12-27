"""SeparatorFit and IconFit -- how private-use glyphs sit in a cell.

Icon fonts draw these to an em of their own, which matches neither the width of a
terminal cell nor the baseline of its text. So their ink is placed by the cell: a
separator fills it, and an icon stands in the middle of it.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import floor
from typing import ClassVar, Self

from imgui_bundle import ImVec2, imgui

__all__ = ["IconFit", "SeparatorFit"]


@dataclass(frozen=True, slots=True)
class SeparatorFit:
    """Stretch a glyph over its whole cell, to join the backgrounds beside it."""

    GLYPHS: ClassVar[range] = range(0xE0B0, 0xE0D8)
    # Baked this much larger than drawn, so that cutting off its outermost texels
    # leaves the shape as it is. At its own size they can be a quarter of it.
    DETAIL: ClassVar[float] = 3.0
    # Slanted hairlines, baked at their own size. Shrinking by three reads two
    # texels in every three, and would make dots of a line one texel wide.
    HAIRLINES: ClassVar[frozenset[str]] = frozenset("\ue0b9\ue0bb\ue0bd\ue0bf")

    cell_w: float

    @property
    def advances_a_cell(self) -> bool:
        """Whether the glyph can share a draw call with its neighbours."""
        return False

    def draw(self, dl: imgui.ImDrawList, at: ImVec2, ink: int, text: str) -> None:
        """Draw ``text`` from edge to edge of the cell at ``at``."""
        size = imgui.get_font_size()
        scale = imgui.get_io().display_framebuffer_scale.x
        glyph = text[0]
        detail = 1.0 if glyph in self.HAIRLINES else self.DETAIL
        # looked up at each draw, because the atlas moves glyphs as it grows
        face = imgui.get_font().get_font_baked(size * detail).find_glyph(ord(glyph))
        # the outermost texels are part covered, and would show as a faint gap
        inset_u = (face.u1 - face.u0) / ((face.x1 - face.x0) * scale)
        inset_v = (face.v1 - face.v0) / ((face.y1 - face.y0) * scale)
        # edges on device pixels, where the backgrounds have theirs
        left, right = (
            floor(x * scale + 0.5) / scale for x in (at.x, at.x + self.cell_w)
        )
        top, bottom = (floor(y * scale + 0.5) / scale for y in (at.y, at.y + size))
        dl.prim_reserve(6, 4)
        dl.prim_rect_uv(
            ImVec2(left, top),
            ImVec2(right, bottom),
            ImVec2(face.u0 + inset_u, face.v0 + inset_v),
            ImVec2(face.u1 - inset_u, face.v1 - inset_v),
            ink,
        )


@dataclass(frozen=True, slots=True)
class IconFit:
    """Draw a glyph as large as its cell allows, in the middle of the cell."""

    TALLEST: ClassVar[float] = 0.75  # of the cell, about a capital and a descender

    cell_w: float
    size: float  # the font size at which the ink fits

    @property
    def advances_a_cell(self) -> bool:
        """Whether the glyph can share a draw call with its neighbours."""
        return False

    @classmethod
    def measure(cls, glyph: str, size: float, cell_w: float) -> Self:
        """Find the largest size, in whole device pixels, whose ink fits."""
        pixel = 1.0 / imgui.get_io().display_framebuffer_scale.x
        font, fitting = imgui.get_font(), floor(size / pixel) * pixel
        while fitting > pixel:
            face = font.get_font_baked(fitting).find_glyph(ord(glyph))
            tall = face.y1 - face.y0
            if face.x1 - face.x0 <= cell_w and tall <= size * cls.TALLEST:
                break
            fitting -= pixel
        return cls(cell_w, fitting)

    def draw(self, dl: imgui.ImDrawList, at: ImVec2, ink: int, text: str) -> None:
        """Draw ``text`` in the middle of the cell at ``at``."""
        scale = imgui.get_io().display_framebuffer_scale.x
        face = imgui.get_font().get_font_baked(self.size).find_glyph(ord(text[0]))
        wide, tall = face.x1 - face.x0, face.y1 - face.y0
        # on device pixels, or every edge of the icon blurs
        left = floor((at.x + (self.cell_w - wide) / 2) * scale + 0.5) / scale
        middle = at.y + (imgui.get_font_size() - tall) / 2
        top = floor(middle * scale + 0.5) / scale
        dl.prim_reserve(6, 4)
        dl.prim_rect_uv(
            ImVec2(left, top),
            ImVec2(left + wide, top + tall),
            ImVec2(face.u0, face.v0),
            ImVec2(face.u1, face.v1),
            ink,
        )
