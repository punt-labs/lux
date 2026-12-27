"""SteadyText -- the text size and spacing menus keep while one of them is open."""

from __future__ import annotations

from contextlib import contextmanager
from typing import TYPE_CHECKING, Any, Self, final

from punt_lux.display.theme.scale import Scale
from punt_lux.display.theme.style_writer import ImGuiStyleWriter

if TYPE_CHECKING:
    from collections.abc import Generator

__all__ = ["SteadyText"]


@final
class SteadyText:
    """Draw menus at the size they had when one opened, until it closes.

    A line that changes the interface's size would otherwise move from under the
    pointer that clicked it.
    """

    _size: float
    _scale: float
    __slots__ = ("_scale", "_size")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._size = 0.0  # what ImGui reads as the size in force
        self._scale = Scale.factor()
        return self

    @contextmanager
    def holding(self, imgui: Any) -> Generator[None]:
        """Hold around the drawing of a menu bar or panel."""
        if not imgui.is_popup_open("", imgui.PopupFlags_.any_popup.value):
            self._size = imgui.get_style().font_size_base
            self._scale = Scale.factor()
        imgui.push_font(None, self._size)
        try:
            with self._spacing(imgui):
                yield
        finally:
            imgui.pop_font()

    @contextmanager
    def _spacing(self, imgui: Any) -> Generator[None]:
        """Hold the style's paddings and spacings, which grow with the text."""
        if self._scale == Scale.factor():
            yield
            return
        style = ImGuiStyleWriter(imgui)
        try:
            with Scale.at(self._scale):
                style.resize()
                yield
        finally:
            style.resize()
