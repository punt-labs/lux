"""ImGuiCheckboxRenderer — Renderer-Protocol adapter for ``CheckboxElement``.

A leaf: paints through a per-paint stateless ``CheckboxRenderer``, which reads
``elem.value`` (the Hub-authoritative state) directly each frame. A genuine user
toggle ``fire``s ``ValueChanged``, wrapped for D21 remote dispatch. ``LeafRenderer``
adds the shared tooltip pass and the geometry capture around it.
"""

from __future__ import annotations

from typing import ClassVar, final

from imgui_bundle import imgui

from punt_lux.display.renderers.checkbox_renderer import CheckboxRenderer
from punt_lux.display.renderers.imgui.column_sizing import ColumnSizing
from punt_lux.display.renderers.imgui.leaf import LeafRenderer
from punt_lux.wire.model.elements.checkbox import CheckboxElement

__all__ = ["ImGuiCheckboxRenderer"]


@final
class ImGuiCheckboxRenderer(LeafRenderer[CheckboxElement]):
    """Paint a CheckboxElement via a per-paint CheckboxRenderer + tooltip."""

    _COLUMN_SIZING: ClassVar[ColumnSizing] = ColumnSizing.FIT
    __slots__ = ()

    def min_width_ems(self) -> float:
        """Return the width, in text lines, of the box and its label."""
        label = imgui.calc_text_size(
            self._elem.label, hide_text_after_double_hash=True
        ).x
        spacing = imgui.get_style().item_inner_spacing.x if label else 0.0
        return ColumnSizing.ems(imgui.get_frame_height() + spacing + label)

    def _paint_widget(self) -> None:
        """Paint the checkbox (fires ValueChanged on toggle)."""
        CheckboxRenderer().render(self._elem)
