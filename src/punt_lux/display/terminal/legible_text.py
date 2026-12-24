"""LegibleText -- the theme's text colours stay readable where they are drawn.

A program picks named colours without knowing what the theme makes of them, so
it can put text on a background of nearly the same lightness.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING, ClassVar

from punt_lux.display.terminal.model import RGB
from punt_lux.terminal.ffi import lib

if TYPE_CHECKING:
    from pyghostty._ffi import GhosttyStylePointer

__all__ = ["LegibleText"]

_MINIMUM_CONTRAST = 4.5
_BLACK: RGB = (0, 0, 0)
_WHITE: RGB = (255, 255, 255)


@dataclass(frozen=True, slots=True)
class LegibleText:
    """A text colour and the background painted behind it."""

    # Block elements and Powerline shapes: their colour is what they show.
    GRAPHICS: ClassVar[re.Pattern[str]] = re.compile("([\u2580-\u259f\ue0b0-\ue0d7]+)")

    text: RGB
    background: RGB

    @staticmethod
    def is_themed(style: GhosttyStylePointer) -> bool:
        """Whether the text's colour is the theme's: a default or one of the 16.

        A 24-bit or 256-colour choice is the program's own, and stays as sent.
        """
        colour = style.bg_color if style.inverse else style.fg_color
        return colour.tag == lib.GHOSTTY_STYLE_COLOR_NONE or (
            colour.tag == lib.GHOSTTY_STYLE_COLOR_PALETTE and colour.value.palette < 16
        )

    @staticmethod
    @lru_cache(maxsize=1024)
    def colour_for(text: RGB, background: RGB) -> RGB:
        """``text`` if it reads on ``background``, else black or white."""
        pair = LegibleText(text, background)
        if pair.contrast() >= _MINIMUM_CONTRAST:
            return text
        return max(
            (_BLACK, _WHITE), key=lambda ink: LegibleText(ink, background).contrast()
        )

    def contrast(self) -> float:
        """Return the WCAG contrast ratio of the two colours."""
        low, high = sorted(map(self._luminance, (self.text, self.background)))
        return (high + 0.05) / (low + 0.05)

    @staticmethod
    def _luminance(colour: RGB) -> float:
        red, green, blue = (
            c / 3294.6 if c <= 10 else ((c / 255 + 0.055) / 1.055) ** 2.4
            for c in colour
        )
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue
