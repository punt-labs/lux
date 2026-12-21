"""Whether the user just clicked the heading rich_md has painted."""

from __future__ import annotations

from typing import ClassVar, Self, final

from imgui_bundle import imgui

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

    # Level 1 to 6 sizes in px: rich_md's regular size times its header factors.
    SIZES: ClassVar[tuple[float, ...]] = (22.7, 21.3, 19.8, 18.4, 17.6, 16.8)
    _LINE: ClassVar[float] = 1.25
    _RULE_MAX_HEIGHT: ClassVar[float] = 2.0

    def __new__(cls, level: int) -> Self:
        self = super().__new__(cls)
        self._size = cls.SIZES[min(max(level, 1), len(cls.SIZES)) - 1]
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
