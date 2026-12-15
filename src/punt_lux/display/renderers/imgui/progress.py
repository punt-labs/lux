# pyright: reportUnknownMemberType=false, reportMissingModuleSource=false
"""ImGuiProgressRenderer — Renderer-Protocol adapter for ``ProgressElement``.

A display-only leaf that draws a single ``imgui.progress_bar`` directly — a
progress bar has no style/color sub-renderer to reuse, so drawing here keeps the
ABC path self-contained (fork, don't mix). ImGui places a bar's own overlay at the
fill edge, where it straddles the filled and empty colours, so the bar is drawn
without one and the label (the percentage when no label is set) is centred on the
bar's rect. ``LeafRenderer`` adds the shared tooltip pass and the geometry capture
around it.
"""

from __future__ import annotations

from typing import final

from imgui_bundle import ImVec2, imgui

from punt_lux.display.renderers.imgui.leaf import LeafRenderer
from punt_lux.wire.model.elements.progress import ProgressElement

__all__ = ["ImGuiProgressRenderer"]

_SHADOW_OFFSET = 1.0
_SHADOW_COLOR = 0xB0000000  # translucent black, ABGR; keeps text legible on both fills


@final
class ImGuiProgressRenderer(LeafRenderer[ProgressElement]):
    """Paint a ProgressElement via imgui.progress_bar + a centred label."""

    __slots__ = ()

    def _paint_widget(self) -> None:
        """Draw the bar, then the label centred on its rect."""
        elem = self._elem
        imgui.progress_bar(elem.fraction, ImVec2(-1, 0), "")
        self._paint_label(elem.label or f"{round(elem.fraction * 100)}%")

    def _paint_label(self, text: str) -> None:
        """Draw ``text`` centred on the bar just painted, clipped to the bar.

        A label wider than the bar keeps its start rather than its centre: it
        begins one frame padding inside the left edge and the clip rect trims
        the overflow, so a long label never spills onto neighbouring widgets.
        """
        lo = imgui.get_item_rect_min()
        hi = imgui.get_item_rect_max()
        size = imgui.calc_text_size(text)
        centred_x = lo.x + (hi.x - lo.x - size.x) / 2
        pos = ImVec2(
            max(lo.x + imgui.get_style().frame_padding.x, centred_x),
            lo.y + (hi.y - lo.y - size.y) / 2,
        )
        draw = imgui.get_window_draw_list()
        draw.push_clip_rect(lo, hi, intersect_with_current_clip_rect=True)
        draw.add_text(
            ImVec2(pos.x + _SHADOW_OFFSET, pos.y + _SHADOW_OFFSET),
            _SHADOW_COLOR,
            text,
        )
        draw.add_text(pos, imgui.get_color_u32(imgui.Col_.text), text)
        draw.pop_clip_rect()
