"""CutText — a text too long for its place: shortened to fit, told whole on hover."""

from __future__ import annotations

from typing import Self, final

from imgui_bundle import imgui

__all__ = ["CutText"]


@final
class CutText:
    """One text that may not fit where it is drawn."""

    _whole: str
    __slots__ = ("_whole",)

    def __new__(cls, whole: str) -> Self:
        self = super().__new__(cls)
        self._whole = whole
        return self

    def fitted(self, room: float) -> str:
        """Return the text, or an ellipsis and as much of its end as has room.

        The end of a path tells two files apart, so the start goes. Nothing is
        returned where not even the ellipsis has room.
        """
        whole = self._whole
        if imgui.calc_text_size(whole).x <= room:
            return whole
        fits, over = 0, len(whole)
        while over - fits > 1:
            middle = (fits + over) // 2
            if imgui.calc_text_size(f"\u2026{whole[-middle:]}").x <= room:
                fits = middle
            else:
                over = middle
        cut = f"\u2026{whole[len(whole) - fits :]}"
        return cut if imgui.calc_text_size(cut).x <= room else ""

    def tell_if_clipped(self, left: float) -> None:
        """Tell the whole text on hover if, drawn from ``left``, any of it is cut.

        The draw list's clip rectangle is the place the text has, be that a
        window, a scrolling region or a table cell.
        """
        draw = imgui.get_window_draw_list()
        right = left + imgui.calc_text_size(self._whole).x
        if left < draw.get_clip_rect_min().x or right > draw.get_clip_rect_max().x:
            self.tell_on_hover()

    def tell_on_hover(self) -> None:
        """Show the whole text while the last item is hovered."""
        hovered = imgui.is_item_hovered(imgui.HoveredFlags_.for_tooltip.value)
        if hovered and imgui.begin_tooltip():
            imgui.text_unformatted(self._whole)
            imgui.end_tooltip()
