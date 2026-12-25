"""TileBorder -- a tile's border and the name set into it."""

from __future__ import annotations

from types import TracebackType
from typing import TYPE_CHECKING, Any, ClassVar, Self, final

from punt_lux.display.theme.scale import Scale
from punt_lux.display.theme.tile_name import TileName

if TYPE_CHECKING:
    from punt_lux.display.theme.lux_theme import LuxTheme

__all__ = ["TileBorder"]


@final
class TileBorder:
    """Push the theme's border for one tile around the tile's ``begin``.

    Entering pushes the style entries, the tile's own background among them; leaving
    pops them. :meth:`paint_name` sets the tile's name into the top border line
    (:class:`TileName`).
    """

    # From the window's edge to its content: 10 in from the border at the sides
    # and 6 below. ImGui pads both ends alike, so the 2 more above are added
    # under the name.
    _CONTENT_PAD: ClassVar[tuple[float, float]] = (12.0, 8.0)
    _UNDER_NAME: ClassVar[float] = 2.0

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
        imgui.push_style_color(
            imgui.Col_.window_bg.value, self._theme.palette.frame.as_tuple()
        )
        imgui.push_style_var(
            imgui.StyleVar_.window_border_size.value, Scale.px(self._theme.TILE_BORDER)
        )
        imgui.push_style_var(
            imgui.StyleVar_.window_padding.value, Scale.pair(*self._CONTENT_PAD)
        )

    def leave_room_for_name(self) -> None:
        """Start the content under the name. Call first inside the tile."""
        imgui = self._imgui
        # An item, not a cursor move, so a tile with nothing in it is still whole.
        imgui.push_style_var(imgui.StyleVar_.item_spacing.value, (0.0, 0.0))
        imgui.dummy(imgui.ImVec2(0.0, Scale.px(self._UNDER_NAME)))
        imgui.pop_style_var()

    def paint_name(self, title: str) -> None:
        """Set ``title`` into the top border line. Call inside the tile's window."""
        TileName(self._imgui, self._theme, is_selected=self._is_selected).paint(title)

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._imgui.pop_style_var(2)
        self._imgui.pop_style_color(2)
