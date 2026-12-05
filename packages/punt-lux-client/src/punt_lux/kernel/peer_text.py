"""Text chosen by a peer, made safe to log or draw."""

from __future__ import annotations

import unicodedata
from collections.abc import Callable
from dataclasses import dataclass

DEFAULT_LIMIT = 64
_LOG_LIMIT = 256
_CUT_MARK = "..."
# Categories shown as nothing, or that move or split the text around them:
# controls, format characters (zero-width, bidirectional, tag), separators,
# surrogates, private use and unassigned code points.
_HIDDEN = frozenset({"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"})
# Assigned characters that draw as blank or change nothing visible: variation
# selectors (Mongolian included), the grapheme joiner, Hangul fillers, Khmer
# inherent vowels and the braille blank.
_BLANK = frozenset("\u034f\u115f\u1160\u3164\uffa0\u2800\u17b4\u17b5") | frozenset(
    chr(c)
    for c in (*range(0x180B, 0x180E), *range(0xFE00, 0xFE10), *range(0xE0100, 0xE01F0))
)

_Escape = Callable[[str], str]


@dataclass(frozen=True, slots=True)
class PeerText:
    """Escape and bound text that a peer chose, so it cannot forge a line."""

    text: str

    def field(self, limit: int = DEFAULT_LIMIT) -> str:
        """Return the text as the inside of a quoted field, at most ``limit`` long.

        Quotes and backslashes are escaped, so the text cannot close the field,
        and every non-ASCII or control character is escaped. A cut text ends in
        ``...`` and the mark counts toward the limit. An escape sequence is never
        split.
        """
        return self._bounded(self._field_piece, limit)

    def line(self, limit: int) -> str:
        """Return the text as free text on one line, at most ``limit`` long.

        Only characters that can split, forge or hide text are escaped: controls,
        format characters such as zero-width and bidirectional marks, separators,
        surrogates, private use, unassigned code points and characters that draw
        as blank (variation selectors and fillers). Quotes and
        backslashes stay as they are, so text that already holds quoted fields
        reads as written.
        """
        return self._bounded(self._line_piece, limit)

    def logged(self) -> str:
        """Return the text as one escaped line short enough for a log record."""
        return self.line(_LOG_LIMIT)

    def _bounded(self, piece_of: _Escape, limit: int) -> str:
        pieces = [piece_of(char) for char in self.text]
        if sum(map(len, pieces)) <= limit:
            return "".join(pieces)
        room = max(limit - len(_CUT_MARK), 0)
        shown = ""
        for piece in pieces:
            if len(shown) + len(piece) > room:
                break
            shown += piece
        return (shown + _CUT_MARK)[: max(limit, 0)]

    @staticmethod
    def _field_piece(char: str) -> str:
        if char == "'":
            return "\\'"
        return char.encode("unicode_escape").decode("ascii")

    @staticmethod
    def _line_piece(char: str) -> str:
        if unicodedata.category(char) in _HIDDEN or char in _BLANK:
            return char.encode("unicode_escape").decode("ascii")
        return char
