"""TileName -- the name set into a tile's top border line."""

from __future__ import annotations

from contextlib import nullcontext
from typing import TYPE_CHECKING, Any, ClassVar, Self, final

from punt_lux.display.fonts import FontLoader
from punt_lux.display.theme.elided_name import ElidedName
from punt_lux.display.theme.scale import Scale

if TYPE_CHECKING:
    from collections.abc import Callable
    from contextlib import AbstractContextManager

    from punt_lux.display.theme.lux_theme import LuxTheme

__all__ = ["TileName"]


@final
class TileName:
    """Break a tile's top border line around its name and draw the name there.

    A selected tile's last part is bold in the text colour; its other parts, and
    all of any other tile's name, are dim and regular. It takes no row from the
    content.
    """

    _INDENT = 14.0
    # Clip to the name's own box, not to its overlap with the window's clip.
    _KEEP_ONLY_THIS_CLIP: ClassVar[bool] = False
    _PAD = 6.0
    # Inter's tails reach a pixel below the box ImGui measures for a line.
    _TAIL = 2.0

    _imgui: Any  # imgui_bundle ships no type stubs
    _theme: LuxTheme
    _face: Callable[[], AbstractContextManager[object]]  # of the last part
    _split: Callable[[ElidedName], tuple[str, str]]  # into dim and inked
    _ink: tuple[float, float, float, float]  # of the last part
    _is_marked: bool  # a mark runs inside the border, to be broken too
    __slots__ = ("_face", "_imgui", "_ink", "_is_marked", "_split", "_theme")

    def __new__(
        cls,
        imgui: Any,
        theme: LuxTheme,
        *,
        is_selected: bool,
        is_marked: bool = False,
    ) -> Self:
        """Build the name of a tile, selected or not."""
        self = super().__new__(cls)
        self._imgui = imgui
        self._theme = theme
        self._is_marked = is_marked
        self._ink = theme.name_for(is_selected=is_selected).as_tuple()
        if is_selected:
            self._face, self._split = FontLoader.header_face, self._parted
        else:
            self._face, self._split = nullcontext, self._whole
        return self

    def paint(self, title: str) -> None:
        """Draw ``title`` in the top border line of the current window.

        It goes into the window's draw list at its top edge, so no layout cursor
        moves and no row is taken.
        """
        imgui = self._imgui
        head, tail, head_width, last = self._fitted(title, imgui.get_window_width())
        origin = imgui.get_window_pos()
        left = origin.x + Scale.px(self._INDENT)
        line = Scale.px(self._theme.TILE_BORDER)
        top = origin.y + line / 2.0 - last.y / 2.0
        start = left + Scale.px(self._PAD)
        right = start + head_width + last.x + Scale.px(self._PAD)
        draw = imgui.get_window_draw_list()
        draw.push_clip_rect(
            imgui.ImVec2(left, top),
            imgui.ImVec2(right, top + last.y + Scale.px(self._TAIL)),
            self._KEEP_ONLY_THIS_CLIP,
        )
        draw.add_rect_filled(
            imgui.ImVec2(left, origin.y),
            imgui.ImVec2(right, origin.y + line + self._mark_width()),
            imgui.get_color_u32(self._theme.palette.frame.as_tuple()),
        )
        if head:
            dim = self._theme.name_for(is_selected=False).as_tuple()
            draw.add_text(imgui.ImVec2(start, top), imgui.get_color_u32(dim), head)
        with self._face():
            draw.add_text(
                imgui.ImVec2(start + head_width, top),
                imgui.get_color_u32(self._ink),
                tail,
            )
        draw.pop_clip_rect()

    def _mark_width(self) -> float:
        return Scale.px(self._theme.INPUT_OWNER_MARK) if self._is_marked else 0.0

    @classmethod
    def inset(cls) -> float:
        """Return how far in from its tile's left edge the name's text starts."""
        return Scale.px(cls._INDENT) + Scale.px(cls._PAD)

    def extent(self, title: str, width: float) -> tuple[float, float]:
        """Return the width and height ``title`` takes in a tile ``width`` wide."""
        _head, _tail, head_width, last = self._fitted(title, width)
        return head_width + last.x, last.y

    def _fitted(self, title: str, width: float) -> tuple[str, str, float, Any]:
        """Cut ``title`` to a tile ``width`` wide, measuring its two parts."""
        imgui = self._imgui
        name = ElidedName(imgui, title, width - 2.0 * self.inset(), self._face)
        head, tail = self._split(name)
        head_width = imgui.calc_text_size(head).x if head else 0.0
        with self._face():
            return head, tail, head_width, imgui.calc_text_size(tail)

    @staticmethod
    def _parted(name: ElidedName) -> tuple[str, str]:
        return name.lead, name.last

    @staticmethod
    def _whole(name: ElidedName) -> tuple[str, str]:
        return "", name.lead + name.last
