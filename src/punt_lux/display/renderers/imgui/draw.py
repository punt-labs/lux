"""ImGuiDrawRenderer — Renderer-Protocol adapter for ``DrawElement``.

A display-only leaf that paints a 2D canvas: the background fill and the typed
command replay. This migration moves *where* the paint lives (the ABC leaf path,
fork-don't-mix) and *who* validates a command (the Hub, via
``DrawCommandDecoder``), not how the commands are drawn — the replay engine is
the existing ``DrawElementRenderer``, composed here rather than reimplemented.
``LeafRenderer`` adds the shared tooltip pass and the geometry capture around it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self, final

from imgui_bundle import imgui

from punt_lux.display.renderers.canvas_view import CanvasView
from punt_lux.display.renderers.draw_element_renderer import DrawElementRenderer
from punt_lux.display.renderers.imgui.column_sizing import ColumnSizing
from punt_lux.display.renderers.imgui.leaf import LeafRenderer
from punt_lux.wire.model.elements.draw import DrawElement

if TYPE_CHECKING:
    from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory

__all__ = ["ImGuiDrawRenderer"]


@final
class ImGuiDrawRenderer(LeafRenderer[DrawElement]):
    """Paint a DrawElement's canvas via the command-replay engine + tooltip pass."""

    _COLUMN_SIZING: ClassVar[ColumnSizing] = ColumnSizing.OWN
    _painter: DrawElementRenderer
    __slots__ = ("_painter",)

    def __new__(cls, elem: DrawElement, factory: ImGuiRendererFactory) -> Self:
        self = super().__new__(cls, elem, factory)
        self._painter = DrawElementRenderer()
        return self

    def min_width_ems(self) -> float:
        """Return the width, in text lines, of the drawing as it is painted."""
        view = CanvasView(imgui.get_cursor_screen_pos())
        return view.length(self._elem.width) / imgui.get_text_line_height()

    def begin(self) -> bool:
        """Put the cursor where the canvas goes, then proceed to paint."""
        # Before the measuring group opens: a move inside it would add the blank
        # space to the left to the recorded rect and the tooltip's hover area.
        if self._elem.align == "center":
            view = CanvasView(imgui.get_cursor_screen_pos())
            room = imgui.get_content_region_avail().x
            imgui.set_cursor_screen_pos(view.centred_in(room, self._elem.width).origin)
        return True

    def _paint_widget(self) -> None:
        """Replay the element's commands onto the ImGui draw list."""
        self._painter.render(self._elem)
