"""TileBorder -- a tile's border and the name set into it."""

from __future__ import annotations

from types import TracebackType
from typing import TYPE_CHECKING, Any, ClassVar, Self, final

from punt_lux.display.theme.elided_text import ElidedText

if TYPE_CHECKING:
    from punt_lux.display.theme.lux_theme import LuxTheme

__all__ = ["TileBorder"]


@final
class TileBorder:
    """Push the theme's border for one tile around the tile's ``begin``.

    Entering pushes the style entries; leaving pops them. :meth:`paint_name` sets
    the tile's name into the top border line, in the border's colour when the tile
    is selected and grey otherwise; it takes no row from the content.
    """

    _INDENT = 10.0
    # Clip to the name's own box, not to its overlap with the window's clip.
    _KEEP_ONLY_THIS_CLIP: ClassVar[bool] = False
    _PAD = 5.0

    _imgui: Any  # imgui_bundle ships no type stubs
    _theme: LuxTheme
    _is_selected: bool
    __slots__ = ("_imgui", "_is_selected", "_theme")

    def __new__(cls, imgui: Any, theme: LuxTheme, *, is_selected: bool) -> Self:
        """Build a border that paints ``theme`` through ``imgui``."""
        self = super().__new__(cls)
        self._imgui = imgui
        self._theme = theme
        self._is_selected = is_selected
        return self

    def __enter__(self) -> None:
        imgui = self._imgui
        colour = self._theme.border_for(is_selected=self._is_selected)
        imgui.push_style_color(imgui.Col_.border.value, colour.as_tuple())
        imgui.push_style_var(
            imgui.StyleVar_.window_border_size.value, self._theme.border_size
        )
        imgui.push_style_var(
            imgui.StyleVar_.window_rounding.value, self._theme.rounding
        )

    def paint_name(self, title: str) -> None:
        """Break the top border line around ``title`` and draw it there.

        Call inside the tile's window. The name is drawn into the window's draw
        list at its top edge, so no layout cursor moves and no row is taken.
        """
        imgui = self._imgui
        theme = self._theme
        origin = imgui.get_window_pos()
        room = imgui.get_window_width() - 2.0 * (self._INDENT + self._PAD)
        shown = ElidedText(imgui, title, room).shown
        size = imgui.calc_text_size(shown)
        left = origin.x + self._INDENT
        top = origin.y + theme.border_size / 2.0 - size.y / 2.0
        right = left + size.x + 2.0 * self._PAD
        name = theme.name_for(is_selected=self._is_selected)
        colour = imgui.get_color_u32(name.as_tuple())
        draw = imgui.get_window_draw_list()
        draw.push_clip_rect(
            imgui.ImVec2(left, top),
            imgui.ImVec2(right, top + size.y),
            self._KEEP_ONLY_THIS_CLIP,
        )
        draw.add_rect_filled(
            imgui.ImVec2(left, origin.y),
            imgui.ImVec2(right, origin.y + theme.border_size),
            imgui.get_color_u32(imgui.Col_.window_bg),
        )
        draw.add_text(imgui.ImVec2(left + self._PAD, top), colour, shown)
        draw.pop_clip_rect()

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._imgui.pop_style_var(2)
        self._imgui.pop_style_color()
