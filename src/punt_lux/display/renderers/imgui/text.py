"""ImGuiTextRenderer — Renderer-Protocol adapter for ``TextElement``.

Paints through a per-paint ``TextRenderer`` (style + color) plus the shared
tooltip pass the factory owns. Text is a leaf, so ``begin`` proceeds and
``end`` is a no-op.
"""

from __future__ import annotations

from typing import ClassVar, final

from punt_lux.display.renderers.imgui.column_sizing import ColumnSizing
from punt_lux.display.renderers.imgui.leaf import LeafRenderer
from punt_lux.display.renderers.text_renderer import TextRenderer
from punt_lux.wire.model.elements.text import TextElement

__all__ = ["ImGuiTextRenderer"]


@final
class ImGuiTextRenderer(LeafRenderer[TextElement]):
    """Paint a TextElement via ElementRenderer's TextRenderer + tooltip pass."""

    __slots__ = ()

    _EMS_PER_CHARACTER: ClassVar[float] = 0.62

    def min_width_ems(self) -> float:
        """Return the width, in text lines, the longest line needs, up to a column.

        A column of text asks for no more than its words, so a content-fit frame
        does not give it an equal share of a wide neighbour; past a readable
        column the text wraps.
        """
        longest = max(map(len, self._elem.content.splitlines()), default=0)
        return min(longest * self._EMS_PER_CHARACTER, ColumnSizing.STRETCH.min_ems)

    def _paint_widget(self) -> None:
        """Paint the text (style + color)."""
        TextRenderer().render(self._elem)
