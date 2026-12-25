"""PopupFrame -- the border of a popup, and the size of a dropped-down menu."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from typing import Any, ClassVar, Self, final

from punt_lux.display.theme.drop_shadow import DropShadow
from punt_lux.display.theme.scale import Scale
from punt_lux.display.theme.worn_palette import WornPalette

__all__ = ["PopupFrame"]


@final
class PopupFrame:
    """Frame the popups opened through ``imgui``.

    :meth:`edged` gives a popup or tooltip the menus' border. A menu's items are
    28 px apart and sit 9 px in from a 4 px padding inside it, and its popup is
    never narrower than 210 px.
    """

    # From the popup's edge to an item's text; half the item spacing, which the
    # highlight takes back, leaves the 5 px of border and padding around it.
    _TEXT_INSET: ClassVar[tuple[float, float]] = (14.0, 12.0)
    _SPACING: ClassVar[tuple[float, float]] = (18.0, 14.0)
    _LEAST_WIDTH: ClassVar[float] = 210.0
    _UNBOUNDED: ClassVar[float] = 10000.0

    _imgui: Any  # imgui_bundle ships no type stubs
    __slots__ = ("_imgui",)

    def __new__(cls, imgui: Any) -> Self:
        """Build the frame of menus painted through ``imgui``."""
        self = super().__new__(cls)
        self._imgui = imgui
        return self

    @contextmanager
    def opening(self) -> Generator[None]:
        """Hold around ``begin_menu``: the popup takes its padding when it begins."""
        imgui = self._imgui
        imgui.set_next_window_size_constraints(
            (Scale.px(self._LEAST_WIDTH), 0.0), (self._UNBOUNDED, self._UNBOUNDED)
        )
        imgui.push_style_var(
            imgui.StyleVar_.window_padding.value, Scale.pair(*self._TEXT_INSET)
        )
        try:
            with self.edged():
                yield
        finally:
            imgui.pop_style_var()

    @contextmanager
    def edged(self) -> Generator[None]:
        """Hold around the begin of a popup or tooltip."""
        imgui = self._imgui
        edge = WornPalette.current().border
        imgui.push_style_color(imgui.Col_.border.value, edge.as_tuple())
        try:
            yield
        finally:
            imgui.pop_style_color()

    @contextmanager
    def items(self) -> Generator[None]:
        """Hold around the entries of an open menu."""
        imgui = self._imgui
        DropShadow(imgui).paint()
        imgui.push_style_var(
            imgui.StyleVar_.item_spacing.value, Scale.pair(*self._SPACING)
        )
        try:
            yield
        finally:
            imgui.pop_style_var()
