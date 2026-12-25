"""BarInk -- menu names on the bar are dim; the open one full, and Lux bold."""

from __future__ import annotations

from contextlib import contextmanager, nullcontext
from typing import TYPE_CHECKING, Any, ClassVar, Self, final

from punt_lux.display.fonts import FontLoader

if TYPE_CHECKING:
    from collections.abc import Generator
    from contextlib import AbstractContextManager

__all__ = ["BarInk"]


@final
class BarInk:
    """Colour the menu names of the bar drawn through ``imgui``."""

    _ALWAYS_FULL: ClassVar[str] = "Lux"

    _imgui: Any  # imgui_bundle ships no type stubs
    __slots__ = ("_imgui",)

    def __new__(cls, imgui: Any) -> Self:
        """Build the ink of the bar painted through ``imgui``."""
        self = super().__new__(cls)
        self._imgui = imgui
        return self

    def over(self, label: str, imgui_id: str) -> AbstractContextManager[object]:
        """Return what to draw the name ``label``, known as ``imgui_id``, inside."""
        if label == self._ALWAYS_FULL:
            return FontLoader.header_face()
        if self._imgui.is_popup_open(imgui_id):
            return nullcontext()
        return self._dimmed()

    @contextmanager
    def _dimmed(self) -> Generator[None]:
        imgui = self._imgui
        dim = imgui.get_style().color_(imgui.Col_.text_disabled)
        imgui.push_style_color(imgui.Col_.text.value, dim)
        try:
            yield
        finally:
            imgui.pop_style_color()
