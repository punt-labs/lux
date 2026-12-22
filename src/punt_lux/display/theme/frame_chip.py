"""FrameChip -- the hover chip a tile shows in place of a title bar."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Self, final

if TYPE_CHECKING:
    from punt_lux.display.frame_presentation import Gesture
    from punt_lux.display.theme.lux_theme import LuxTheme

__all__ = ["FrameChip"]


@final
class FrameChip:
    """A small chip over a tile's top-right corner: title, dock and end buttons.

    It shows only while the pointer is in the tile's top strip, a band the height
    of the chip along the tile's top edge, so it covers content only when the user
    reaches for it. It takes no space from content and paints on the foreground
    draw list, so a table or scroll area inside the tile cannot cover it. Its
    buttons are hit-tested here against the pointer, not submitted as ImGui items,
    for the same reason.
    """

    _DOCK = "\u2013"
    _END = "\u00d7"

    _imgui: Any  # imgui_bundle ships no type stubs
    _theme: LuxTheme
    __slots__ = ("_imgui", "_theme")

    def __new__(cls, imgui: Any, theme: LuxTheme) -> Self:
        """Build a chip that paints ``theme`` through ``imgui``."""
        self = super().__new__(cls)
        self._imgui = imgui
        self._theme = theme
        return self

    def paint(self, title: str, *, offers_end: bool) -> Gesture:
        """Paint the chip if the pointer is in the strip; return the button clicked."""
        imgui = self._imgui
        pad = imgui.get_style().frame_padding.x
        height = imgui.get_font_size() + 2.0 * pad
        labels = (self._DOCK, self._END) if offers_end else (self._DOCK,)
        title_w = imgui.calc_text_size(title).x
        width = title_w + (height + pad) * len(labels) + 2.0 * pad
        origin = imgui.get_window_pos()
        inset = self._theme.border_size
        left = origin.x + imgui.get_window_width() - width - inset
        top = origin.y + inset
        strip_low = imgui.ImVec2(origin.x, origin.y)
        strip_high = imgui.ImVec2(origin.x + imgui.get_window_width(), top + height)
        if not imgui.is_mouse_hovering_rect(strip_low, strip_high):
            return "none"
        draw = imgui.get_foreground_draw_list()
        draw.add_rect_filled(
            imgui.ImVec2(left, top),
            imgui.ImVec2(left + width, top + height),
            imgui.get_color_u32(self._theme.chip_background.as_tuple()),
        )
        text = imgui.get_color_u32(self._theme.chip_text.as_tuple())
        draw.add_text(imgui.ImVec2(left + pad, top + pad), text, title)
        gesture: Gesture = "none"
        button_left = left + pad + title_w + pad
        for label in labels:
            if self._button(button_left, top, height, label):
                gesture = "ended" if label == self._END else "minimized"
            button_left += height + pad
        return gesture

    def _button(self, left: float, top: float, size: float, label: str) -> bool:
        """Draw one square button; return whether the pointer pressed it this frame."""
        imgui = self._imgui
        low = imgui.ImVec2(left, top)
        high = imgui.ImVec2(left + size, top + size)
        hovered = bool(imgui.is_mouse_hovering_rect(low, high))
        draw = imgui.get_foreground_draw_list()
        if hovered:
            draw.add_rect_filled(
                low,
                high,
                imgui.get_color_u32(self._theme.active_border.as_tuple()),
            )
        glyph = imgui.calc_text_size(label)
        draw.add_text(
            imgui.ImVec2(left + (size - glyph.x) / 2, top + (size - glyph.y) / 2),
            imgui.get_color_u32(self._theme.chip_text.as_tuple()),
            label,
        )
        return hovered and bool(imgui.is_mouse_clicked(0))
