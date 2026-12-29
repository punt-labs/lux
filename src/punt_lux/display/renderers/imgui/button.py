"""ImGuiButtonRenderer — Renderer-Protocol adapter for ``ButtonElement``.

A leaf: paints through a per-paint ``ButtonRenderer`` (whose click ``fire``s
``ButtonClicked``, wrapped for D21 remote dispatch). ``LeafRenderer`` adds the
shared tooltip pass and the geometry capture around it.
"""

from __future__ import annotations

from typing import ClassVar, final

from imgui_bundle import imgui

from punt_lux.display.renderers._arrow import ArrowDirections
from punt_lux.display.renderers.button_renderer import ButtonRenderer
from punt_lux.display.renderers.imgui.column_sizing import ColumnSizing
from punt_lux.display.renderers.imgui.leaf import LeafRenderer
from punt_lux.display.theme.scale import Scale
from punt_lux.wire.model.elements.button import ButtonElement

__all__ = ["ImGuiButtonRenderer"]


@final
class ImGuiButtonRenderer(LeafRenderer[ButtonElement]):
    """Paint a ButtonElement via a per-paint ButtonRenderer + tooltip."""

    _COLUMN_SIZING: ClassVar[ColumnSizing] = ColumnSizing.FIT
    __slots__ = ()

    def min_width_ems(self) -> float:
        """Return the width, in text lines, of the button as it is painted."""
        return ColumnSizing.ems(self._painted_width())

    def _painted_width(self) -> float:
        elem = self._elem
        # An arrow naming no direction is painted as a plain labelled button.
        if elem.arrow and ArrowDirections().resolve(elem.arrow) is not None:
            return imgui.get_frame_height()
        if elem.width and not (elem.arrow or elem.small):
            return Scale.px(elem.width)
        label = imgui.calc_text_size(elem.label, hide_text_after_double_hash=True)
        return label.x + 2.0 * imgui.get_style().frame_padding.x

    def _paint_widget(self) -> None:
        """Paint the button (fires ButtonClicked on click)."""
        ButtonRenderer().render(self._elem)
