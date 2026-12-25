"""FrameInfoGlyph — the title-bar "i" disc: where it sits, how it paints, a click.

Placed just left of the frame's native close x, painted by ``GlyphPainter``,
and hit-tested by ``GlyphHit``, which counts the mouse only while nothing but
this frame (or its own open info popup) is in front of the disc. Mouse edges
are read by ``GlyphReading``: a click is the release of a press that did not
drag, and the press edge is reported too.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from imgui_bundle import ImVec2

from punt_lux.display.menus.glyph_hit import GlyphHit
from punt_lux.display.menus.glyph_painter import GlyphPainter
from punt_lux.display.menus.glyph_reading import GlyphReading
from punt_lux.display.theme.float_border import FloatBorder

if TYPE_CHECKING:
    from punt_lux.display.menus.glyph_canvas import GlyphCanvas

__all__ = ["FrameInfoGlyph"]


@final
class FrameInfoGlyph:
    """The info disc, just left of the frame's native close x."""

    _GAP = 4.0
    _SCALE = 0.625  # glyph diameter as a fraction of the title-bar band

    _hit: GlyphHit
    _painter: GlyphPainter
    __slots__ = ("_hit", "_painter")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._hit = GlyphHit()
        self._painter = GlyphPainter()
        return self

    @classmethod
    def reserved_width(cls, band: float) -> float:
        """Return the width the disc and the close button take at the title bar's right.

        The title text must end before this much of the window's right edge.

        Args:
            band: The title-bar height, which sizes the close button and the disc.
        """
        return cls._right_inset(band) + cls._diameter(band)

    @classmethod
    def _diameter(cls, band: float) -> float:
        """Return the disc's diameter for a title bar ``band`` tall."""
        return band * cls._SCALE

    @classmethod
    def _right_inset(cls, band: float) -> float:
        """Return how far the disc's right edge sits from the window's right edge.

        The close button takes one ``band``, then the gap. ``render`` places the
        disc by this and ``reserved_width`` adds the diameter to it, so the
        painted disc and the width the title floor reserves cannot drift apart.
        """
        return band + cls._GAP

    def render(self, canvas: GlyphCanvas) -> GlyphReading:
        """Paint the glyph into the current window and read the mouse on it.

        The reading's anchor is the glyph's top-left corner, where the popup sits.
        """
        imgui = canvas.imgui
        pos, size = imgui.get_window_pos(), imgui.get_window_size()
        far = ImVec2(pos.x + size.x, pos.y + size.y)
        band = FloatBorder.title_band()
        glyph = self._diameter(band)
        high = ImVec2(far.x - self._right_inset(band), pos.y + (band + glyph) / 2)
        low = ImVec2(high.x - glyph, high.y - glyph)
        hovered = self._hit.is_on(canvas, low, high)
        self._painter.paint(imgui, (pos, far), (low, high), hovered=hovered)
        return GlyphReading.read(imgui, (low.x, low.y), hovered=hovered)
