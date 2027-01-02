"""TileBorder -- a tile's border and the name set into it."""

from __future__ import annotations

from contextlib import contextmanager
from types import TracebackType
from typing import TYPE_CHECKING, Any, ClassVar, Self, final

from punt_lux.display.theme.look_dot import LookDot
from punt_lux.display.theme.scale import Scale
from punt_lux.display.theme.source_mark import NO_SOURCE, SourceMark
from punt_lux.display.theme.tile_name import TileName

if TYPE_CHECKING:
    from collections.abc import Generator

    from punt_lux.display.replica.frame import Frame
    from punt_lux.display.theme.lux_theme import LuxTheme

__all__ = ["TileBorder"]


@final
class TileBorder:
    """Push the theme's border for one tile around the tile's ``begin``.

    Entering pushes the style entries, the tile's own background among them; leaving
    pops them. :meth:`paint_name` sets the tile's name into the top border line
    (:class:`TileName`), and :meth:`paint_mark` rules the line that tells the
    input owner from the selected tile.
    """

    # From the window's edge to its content: 10 in from the border at the sides
    # and 6 below. ImGui pads both ends alike, so the 2 more above are added
    # under the name.
    _CONTENT_PAD: ClassVar[tuple[float, float]] = (12.0, 8.0)
    _UNDER_NAME: ClassVar[float] = 2.0
    # Clip the mark to the whole window, not to the window's inner clip.
    _KEEP_ONLY_THIS_CLIP: ClassVar[bool] = False
    _INTERSECT_WINDOW_CLIP: ClassVar[bool] = True
    # In the border's run before the name, so it covers none of it.
    _DOT_AT: ClassVar[float] = 9.0

    _imgui: Any  # imgui_bundle ships no type stubs
    _theme: LuxTheme
    _is_selected: bool
    _is_marked: bool
    __slots__ = ("_imgui", "_is_marked", "_is_selected", "_theme")

    def __new__(
        cls,
        imgui: Any,
        theme: LuxTheme,
        *,
        is_selected: bool,
        is_input_owner: bool = False,
    ) -> Self:
        """Build a border that paints ``theme`` through ``imgui``."""
        self = super().__new__(cls)
        self._imgui = imgui
        self._theme = theme
        self._is_selected = is_selected
        self._is_marked = is_input_owner and not is_selected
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

    @contextmanager
    def content_below_name(self) -> Generator[None]:
        """Clip what is painted inside to under the name. Call inside the tile.

        The name hangs below the border, past where ImGui clips scrolled
        content. A clip, unlike paint laid over it, also bounds the child
        windows the content opens, and unscrolled content starts at its edge.
        """
        imgui = self._imgui
        origin = imgui.get_window_pos()
        top = Scale.px(self._CONTENT_PAD[1]) + Scale.px(self._UNDER_NAME)
        width, height = imgui.get_window_width(), imgui.get_window_height()
        imgui.push_clip_rect(
            imgui.ImVec2(origin.x, origin.y + top),
            imgui.ImVec2(origin.x + width, origin.y + height),
            self._INTERSECT_WINDOW_CLIP,
        )
        try:
            yield
        finally:
            imgui.pop_clip_rect()

    def paint_frame_name(self, title: str, frame: Frame) -> None:
        """Set the name and its current attribution into the same border."""
        self.paint_name(title, SourceMark.of(frame))

    def paint_name(self, title: str, source: SourceMark = NO_SOURCE) -> None:
        """Set ``title`` into the top border line. Call inside the tile's window."""
        TileName(
            self._imgui,
            self._theme,
            is_selected=self._is_selected,
            is_marked=self._is_marked,
        ).paint(title, source)

    def paint_dot(self) -> None:
        """Break the border before the name and dot it. Call inside the tile."""
        imgui = self._imgui
        origin = imgui.get_window_pos()
        x = origin.x + Scale.px(self._DOT_AT)
        y = origin.y + Scale.px(self._theme.TILE_BORDER) / 2.0
        reach = LookDot.radius() + Scale.px(2.0)
        low = imgui.ImVec2(x - reach, y - reach)
        high = imgui.ImVec2(x + reach, y + reach)
        draw = imgui.get_window_draw_list()
        draw.push_clip_rect(low, high, self._KEEP_ONLY_THIS_CLIP)
        ground = self._theme.palette.frame.as_tuple()
        draw.add_rect_filled(low, high, imgui.get_color_u32(ground))
        LookDot(imgui).paint(draw, x, y)
        draw.pop_clip_rect()

    def paint_mark(self) -> None:
        """Rule the input owner's mark just inside its border.

        A selected tile gets none: its bright border says both. Call inside the
        tile's window.
        """
        if not self._is_marked:
            return
        imgui = self._imgui
        origin = imgui.get_window_pos()
        width, height = imgui.get_window_width(), imgui.get_window_height()
        inset = Scale.px(self._theme.TILE_BORDER)
        low = imgui.ImVec2(origin.x + inset, origin.y + inset)
        high = imgui.ImVec2(origin.x + width - inset, origin.y + height - inset)
        draw = imgui.get_window_draw_list()
        # The window's own clip stops short of its border, where the mark goes.
        corner = imgui.ImVec2(origin.x + width, origin.y + height)
        draw.push_clip_rect(origin, corner, self._KEEP_ONLY_THIS_CLIP)
        draw.add_rect(
            low,
            high,
            imgui.get_color_u32(self._theme.input_owner_mark.as_tuple()),
            thickness=Scale.px(self._theme.INPUT_OWNER_MARK),
        )
        draw.pop_clip_rect()

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._imgui.pop_style_var(2)
        self._imgui.pop_style_color(2)
