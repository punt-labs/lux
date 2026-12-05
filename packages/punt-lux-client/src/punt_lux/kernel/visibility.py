"""Which characters show as nothing, or move the text around them."""

from __future__ import annotations

import unicodedata
from typing import ClassVar


class Visibility:
    """The rules for what a peer's text may draw, shared by every place it is shown.

    A character is hidden when it is a control, a format character (zero-width,
    bidirectional, tag), a separator, a surrogate, private use or unassigned.
    Others draw as blank even though they are assigned: variation selectors
    (Mongolian included), the grapheme joiner, Hangul fillers, Khmer inherent
    vowels and the braille blank. A text with no character that draws shows as
    nothing.
    """

    HIDDEN: ClassVar[frozenset[str]] = frozenset(
        {"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"}
    )
    BLANK: ClassVar[frozenset[str]] = frozenset(
        "\u034f\u115f\u1160\u3164\uffa0\u2800\u17b4\u17b5"
    ) | frozenset(
        chr(c)
        for c in (
            *range(0x180B, 0x1810),
            *range(0xFE00, 0xFE10),
            *range(0xE0100, 0xE01F0),
        )
    )

    @classmethod
    def hides(cls, char: str) -> bool:
        """Whether ``char`` is hidden or draws as blank."""
        return unicodedata.category(char) in cls.HIDDEN or char in cls.BLANK

    @classmethod
    def has_hidden_category(cls, text: str) -> bool:
        """Whether ``text`` holds a control, format, separator or unassigned char."""
        return any(unicodedata.category(char) in cls.HIDDEN for char in text)

    @classmethod
    def shows_as_blank(cls, text: str) -> bool:
        """Whether no character of a non-empty ``text`` draws anything.

        Every character is hidden, blank-drawing or a space (category Zs). A text
        with one visible character beside blank ones draws, so an emoji and its
        variation selector are fine. An empty text is not blank: it has nothing
        to show and says so.
        """
        return bool(text) and all(
            cls.hides(char) or unicodedata.category(char) == "Zs" for char in text
        )
