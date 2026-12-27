"""Whether the user just clicked the heading rich_md has painted."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self, final

from imgui_bundle import imgui

from punt_lux.display.fonts import FontLoader
from punt_lux.display.theme.scale import Scale

if TYPE_CHECKING:
    from punt_lux.wire.model.elements.markdown_option_groups import MarkdownSizes
    from punt_lux.wire.model.heading_interaction import HeadingLevel

__all__ = ["HeadingHit"]


@final
class HeadingHit:
    """Hit-test a heading from the last item rich_md left behind.

    rich_md calls back after each heading. A level 3 or lower heading leaves its
    text as the last item; levels 1 and 2 leave the one-pixel rule beneath the
    text, so the text is the band of one heading line above it.
    """

    _size: float
    __slots__ = ("_size",)

    _LINE: ClassVar[float] = 1.25
    _RULE_MAX_HEIGHT: ClassVar[float] = 2.0

    def __new__(cls, level: HeadingLevel, sizes: MarkdownSizes) -> Self:
        self = super().__new__(cls)
        body = sizes.body_px(FontLoader.default_size)
        self._size = Scale.px(body * sizes.header_size_factors[level - 1])
        return self

    def clicked(self) -> bool:
        """Report whether a mouse press landed on the heading just painted."""
        if not imgui.is_mouse_clicked(0) or not imgui.is_window_hovered():
            return False
        low, high = imgui.get_item_rect_min(), imgui.get_item_rect_max()
        top = low.y
        if high.y - low.y <= self._RULE_MAX_HEIGHT:
            top = low.y - self._size * self._LINE
        mouse = imgui.get_mouse_pos()
        return low.x <= mouse.x <= high.x and top <= mouse.y <= high.y
