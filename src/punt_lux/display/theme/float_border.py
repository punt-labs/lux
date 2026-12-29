"""FloatBorder -- a floating frame's border and the rule under its title bar."""

from __future__ import annotations

from types import TracebackType
from typing import TYPE_CHECKING, Any, ClassVar, Self, final

if TYPE_CHECKING:
    from contextlib import AbstractContextManager

    from punt_lux.display.theme.palette import Palette

from punt_lux.display.fonts import FontLoader
from punt_lux.display.theme.drop_shadow import DropShadow
from punt_lux.display.theme.look_dot import LookDot
from punt_lux.display.theme.lux_theme import LuxTheme
from punt_lux.display.theme.scale import Scale

__all__ = ["FloatBorder"]


@final
class FloatBorder:
    """Push the border of one floating frame or modal around its ``begin``.

    The selected frame's border is ink. :meth:`paint_edges` draws the
    shadow and the hairline that parts the title bar from the content.
    """

    # 12 px of content padding inside the 1 px border.
    _CONTENT_PAD: ClassVar[tuple[float, float]] = (13.0, 13.0)
    _TITLE_HEIGHT: ClassVar[float] = 24.0
    _TITLE_PAD: ClassVar[float] = 10.0  # from the frame's left edge to the title
    # Clip the dot to the title bar, not to the window's inner clip.
    _KEEP_ONLY_THIS_CLIP: ClassVar[bool] = False

    _imgui: Any  # imgui_bundle ships no type stubs
    _palette: Palette
    _is_selected: bool
    _title_face: AbstractContextManager[None]
    _shadow: DropShadow
    __slots__ = ("_imgui", "_is_selected", "_palette", "_shadow", "_title_face")

    def __new__(cls, imgui: Any, palette: Palette, *, is_selected: bool) -> Self:
        """Build a border that paints ``palette`` through ``imgui``."""
        self = super().__new__(cls)
        self._imgui = imgui
        self._palette = palette
        self._is_selected = is_selected
        self._title_face = FontLoader.header_face()
        self._shadow = DropShadow(imgui)
        return self

    @classmethod
    def modal(cls, imgui: Any, palette: Palette) -> Self:
        """Build the border of a dialog or modal: selected, with a deeper shadow."""
        self = cls(imgui, palette, is_selected=True)
        self._shadow = DropShadow.for_modal(imgui)
        return self

    @classmethod
    def title_band(cls) -> float:
        """Return how tall a floating frame's title bar is."""
        return Scale.px(cls._TITLE_HEIGHT)

    @classmethod
    def title_pad(cls) -> float:
        """Return the room at each end of a floating frame's title bar."""
        return Scale.px(cls._TITLE_PAD)

    def paint_dot(self) -> None:
        """Dot the title bar where the name would start. Call inside the window."""
        imgui = self._imgui
        origin = imgui.get_window_pos()
        x = origin.x + self.title_pad() + LookDot.radius()
        y = origin.y + self.title_band() / 2.0
        corner = imgui.ImVec2(
            origin.x + imgui.get_window_width(), origin.y + self.title_band()
        )
        draw = imgui.get_window_draw_list()
        draw.push_clip_rect(origin, corner, self._KEEP_ONLY_THIS_CLIP)
        LookDot(imgui).paint(draw, x, y)
        draw.pop_clip_rect()

    @classmethod
    def content_pad(cls) -> tuple[float, float]:
        """Return a floating frame's padding from its edge to its content."""
        return Scale.pair(*cls._CONTENT_PAD)

    def __enter__(self) -> None:
        imgui = self._imgui
        # ImGui sizes a title bar from the face and padding in force at begin.
        self._title_face.__enter__()
        above = (Scale.px(self._TITLE_HEIGHT) - imgui.get_font_size()) / 2.0
        imgui.push_style_var(
            imgui.StyleVar_.frame_padding.value, (Scale.px(self._TITLE_PAD), above)
        )
        colour = self._palette.border_for(is_selected=self._is_selected)
        imgui.push_style_color(imgui.Col_.border.value, colour.as_tuple())
        imgui.push_style_var(
            imgui.StyleVar_.window_border_size.value, Scale.px(LuxTheme.FRAME_BORDER)
        )
        imgui.push_style_var(imgui.StyleVar_.window_padding.value, self.content_pad())

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._imgui.pop_style_var(3)
        self._imgui.pop_style_color()
        self._title_face.__exit__(exc_type, exc, tb)

    def paint_edges(self, *, has_title: bool, casts_shadow: bool) -> None:
        """Draw the shadow and title hairline. Call inside the frame's window.

        A see-through frame casts none: the shadow would ring an empty middle.
        """
        imgui = self._imgui
        if casts_shadow:
            self._shadow.paint()
        if not has_title:
            return
        edge = Scale.px(LuxTheme.FRAME_BORDER)
        origin = imgui.get_window_pos()
        right = origin.x + imgui.get_window_width() - edge
        y = origin.y + Scale.px(self._TITLE_HEIGHT) - edge / 2.0
        draw = imgui.get_window_draw_list()
        draw.push_clip_rect(
            imgui.ImVec2(origin.x, origin.y),
            imgui.ImVec2(right, y + edge),
            intersect_with_current_clip_rect=False,
        )
        draw.add_line(
            imgui.ImVec2(origin.x + edge, y),
            imgui.ImVec2(right, y),
            imgui.get_color_u32(self._palette.hairline.as_tuple()),
            edge,
        )
        draw.pop_clip_rect()
