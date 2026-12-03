"""Text chosen by a peer, made safe to log or draw."""

from __future__ import annotations

import unicodedata
from collections.abc import Callable
from dataclasses import dataclass

DEFAULT_LIMIT = 64
_CUT_MARK = "..."
# Categories shown as nothing, or that move or split the text around them:
# controls, format characters (zero-width, bidirectional, tag), separators,
# surrogates, private use and unassigned code points.
_HIDDEN = frozenset({"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"})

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
        surrogates, private use and unassigned code points. Quotes and
        backslashes stay as they are, so text that already holds quoted fields
        reads as written.
        """
        return self._bounded(self._line_piece, limit)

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
        return shown + _CUT_MARK

    @staticmethod
    def _field_piece(char: str) -> str:
        if char == "'":
            return "\\'"
        return char.encode("unicode_escape").decode("ascii")

    @staticmethod
    def _line_piece(char: str) -> str:
        if unicodedata.category(char) in _HIDDEN:
            return char.encode("unicode_escape").decode("ascii")
        return char
