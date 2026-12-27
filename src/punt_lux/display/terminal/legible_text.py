"""LegibleText -- terminal text stays readable where it is drawn.

A program picks its colours without knowing the theme, so it can put text on a
background of nearly the same lightness.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING, ClassVar

if TYPE_CHECKING:
    from punt_lux.display.terminal.model import RGB

__all__ = ["LegibleText"]

_MINIMUM_CONTRAST = 4.5
_BLACK: RGB = (0, 0, 0)
_WHITE: RGB = (255, 255, 255)


@dataclass(frozen=True, slots=True)
class LegibleText:
    """A text colour and the background painted behind it."""

    # Block elements, braille and Powerline shapes: their colour is what they show.
    GRAPHICS: ClassVar[re.Pattern[str]] = re.compile(
        "([\u2580-\u259f\u2800-\u28ff\ue0b0-\ue0d7]+)"
    )

    text: RGB
    background: RGB

    @staticmethod
    @lru_cache(maxsize=4096)
    def colour_for(text: RGB, background: RGB) -> RGB:
        """``text`` if it reads on ``background``, else the same hue that does.

        The colour moves towards black or white, only as far as it must, so a
        pale yellow on white turns dark yellow and not black.
        """
        pair = LegibleText(text, background)
        if pair.contrast() >= _MINIMUM_CONTRAST:
            return text
        # One of black and white always reaches the minimum; where both do,
        # take the shorter way.
        steps = {
            end: pair._steps_towards(end)
            for end in (_BLACK, _WHITE)
            if LegibleText(end, background).contrast() >= _MINIMUM_CONTRAST
        }
        end = min(steps, key=steps.__getitem__)
        return pair._moved(end, steps[end])

    def _moved(self, end: RGB, step: int) -> RGB:
        """Return the text colour ``step``/255 of the way to ``end``."""
        red, green, blue = (
            round(c + (e - c) * step / 255) for c, e in zip(self.text, end, strict=True)
        )
        return (red, green, blue)

    def _steps_towards(self, end: RGB) -> int:
        """Return the fewest steps towards ``end`` at which the text reads."""
        behind = self._luminance(self.background)
        beyond = self._luminance(end) > behind
        low, high = 0, 255
        while low < high:
            middle = (low + high) // 2
            moved = LegibleText(self._moved(end, middle), self.background)
            # Past the background's lightness, contrast only grows.
            if (self._luminance(moved.text) > behind) == beyond and (
                moved.contrast() >= _MINIMUM_CONTRAST
            ):
                high = middle
            else:
                low = middle + 1
        return low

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
