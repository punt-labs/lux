"""Text chosen by a terminal peer, made safe to log or draw."""

from __future__ import annotations

from typing import Self

DEFAULT_LIMIT = 64
_CUT_MARK = "\u2026"


class PeerText:
    """Escape and bound text that a peer chose, so it cannot forge a line."""

    _text: str

    def __new__(cls, text: str) -> Self:
        self = super().__new__(cls)
        self._text = text
        return self

    def clipped(self, limit: int = DEFAULT_LIMIT) -> str:
        """Return the text escaped, at most ``limit`` characters, marked if cut.

        No raw newline or unescaped quote survives. The limit counts escaped
        characters, and an escape sequence is never split.
        """
        shown = ""
        for char in self._text:
            piece = self._escaped(char)
            if len(shown) + len(piece) > limit:
                return shown + _CUT_MARK
            shown += piece
        return shown

    @staticmethod
    def _escaped(char: str) -> str:
        if char == "'":
            return "\\'"
        return char.encode("unicode_escape").decode("ascii")
