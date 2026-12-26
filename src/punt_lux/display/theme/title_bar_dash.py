"""TitleBarDash -- the dock button in a floating frame's title bar."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar, Self, final

from punt_lux.display.theme.float_border import FloatBorder

if TYPE_CHECKING:
    from punt_lux.display.title_bar_slots import TitleBarSlots

__all__ = ["TitleBarDash"]


@final
class TitleBarDash:
    """An en dash beside the close button, a real ImGui button.

    Being a button, a press on it does not start a window move. It is added
    without taking part in layout, so it never widens a frame that fits its
    content.
    """

    _ID = "##title_dash"
    _GLYPH: ClassVar[str] = "\u2013"

    _imgui: Any  # imgui_bundle ships no type stubs
    __slots__ = ("_imgui",)

    def __new__(cls, imgui: Any) -> Self:
        """Build a dash painted through ``imgui``."""
        self = super().__new__(cls)
        self._imgui = imgui
        return self

    def paint(self, slots: TitleBarSlots) -> bool:
        """Draw the dash in the current window's title bar; return True if pressed.

        A window ImGui has docked into a tab bar has no title bar, so no dash.
        """
        imgui = self._imgui
        if not slots.has_dock or imgui.is_window_docked():
            return False
        origin = imgui.get_window_pos()
        width = imgui.get_window_width()
        band = FloatBorder.title_band()
        side = slots.size(band)
        high = imgui.ImVec2(
            origin.x + width - slots.dock_inset(band), origin.y + (band + side) / 2
        )
        low = imgui.ImVec2(high.x - side, high.y - side)
        # The title bar lies outside the content clip rect, which culls items.
        imgui.push_clip_rect(
            (origin.x, origin.y),
            (origin.x + width, origin.y + band),
            intersect_with_current_clip_rect=False,
        )
        pressed, hovered, held = self._press(low, high)
        if hovered:
            fill = imgui.Col_.button_active if held else imgui.Col_.button_hovered
            self._halo(low, high, fill.value)
        self._glyph(low, high)
        imgui.pop_clip_rect()
        return pressed

    def _press(self, low: Any, high: Any) -> tuple[bool, bool, bool]:
        imgui = self._imgui
        item = imgui.internal.ImRect(low, high)
        item_id = imgui.get_id(self._ID)
        # A pointer control only: keyboard navigation never lands on it.
        no_nav = imgui.ItemFlags_.no_nav.value
        if not imgui.internal.item_add(item, item_id, None, no_nav):
            return False, False, False
        pressed, hovered, held = imgui.internal.button_behavior(
            item, item_id, out_hovered=False, out_held=False
        )
        return bool(pressed), bool(hovered), bool(held)

    def _halo(self, low: Any, high: Any, colour: int) -> None:
        """Light the disc behind the glyph, as ImGui's close button does."""
        imgui = self._imgui
        centre = imgui.ImVec2((low.x + high.x) / 2, (low.y + high.y) / 2)
        imgui.get_window_draw_list().add_circle_filled(
            centre, (high.x - low.x) / 2 + 1.0, imgui.get_color_u32(colour)
        )

    def _glyph(self, low: Any, high: Any) -> None:
        imgui = self._imgui
        text = imgui.calc_text_size(self._GLYPH)
        at = imgui.ImVec2((low.x + high.x - text.x) / 2, (low.y + high.y - text.y) / 2)
        colour = imgui.get_color_u32(imgui.Col_.text.value)
        imgui.get_window_draw_list().add_text(at, colour, self._GLYPH)
