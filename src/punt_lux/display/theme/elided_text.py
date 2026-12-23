"""ElidedText -- a piece of text fitted to a pixel width."""

from __future__ import annotations

from typing import Any, Self, final

__all__ = ["ElidedText"]


@final
class ElidedText:
    """Text that fits ``width`` pixels, ending in an ellipsis when it was cut.

    The width is measured with the font ``imgui`` draws in. Text that already
    fits is kept whole.
    """

    _ELLIPSIS = "\u2026"

    _shown: str
    __slots__ = ("_shown",)

    def __new__(cls, imgui: Any, text: str, width: float) -> Self:
        """Fit ``text`` to ``width`` pixels as ``imgui`` measures them."""
        self = super().__new__(cls)
        self._shown = cls._fitted(imgui, text, width)
        return self

    @property
    def shown(self) -> str:
        """The text to draw: the whole text, or its head and an ellipsis."""
        return self._shown

    @classmethod
    def _fitted(cls, imgui: Any, text: str, width: float) -> str:
        if imgui.calc_text_size(text).x <= width:
            return text
        cut = text
        while cut and imgui.calc_text_size(cut + cls._ELLIPSIS).x > width:
            cut = cut[:-1]
        return cut + cls._ELLIPSIS
