"""FrameInfoGlyph — the title-bar "i" disc: where it sits, how it paints, a click.

Placed where ``TitleBarSlots`` puts it, painted by ``GlyphPainter``,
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
    """The info disc, leftmost of the title bar's buttons."""

    _hit: GlyphHit
    _painter: GlyphPainter
    __slots__ = ("_hit", "_painter")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._hit = GlyphHit()
        self._painter = GlyphPainter()
        return self

    def render(self, canvas: GlyphCanvas) -> GlyphReading:
        """Paint the glyph into the current window and read the mouse on it.

        The reading's anchor is the glyph's top-left corner, where the popup sits.
        """
        imgui = canvas.imgui
        pos, size = imgui.get_window_pos(), imgui.get_window_size()
        far = ImVec2(pos.x + size.x, pos.y + size.y)
        band = FloatBorder.title_band()
        glyph = canvas.slots.size(band)
        high = ImVec2(far.x - canvas.slots.info_inset(band), pos.y + (band + glyph) / 2)
        low = ImVec2(high.x - glyph, high.y - glyph)
        hovered = self._hit.is_on(canvas, low, high)
        if canvas.source.label:
            canvas.source.paint(imgui, low, high)
        else:
            self._painter.paint(imgui, (pos, far), (low, high), hovered=hovered)
        return GlyphReading.read(imgui, (low.x, low.y), hovered=hovered)
