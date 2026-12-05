"""Text chosen by a peer, made safe to log or draw."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from punt_lux.kernel.visibility import Visibility

DEFAULT_LIMIT = 64
_LOG_LIMIT = 256
_CUT_MARK = "..."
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
        pieces, total = self._escaped_up_to(piece_of, limit)
        return "".join(pieces) if total <= limit else self._cut(pieces, limit)

    def _escaped_up_to(self, piece_of: _Escape, limit: int) -> tuple[list[str], int]:
        """Escape characters until their pieces are longer than ``limit``.

        Returns the pieces and their total length; a total over ``limit`` means
        the text is cut, and the rest of it was never escaped.
        """
        pieces: list[str] = []
        total = 0
        for char in self.text:
            pieces.append(piece_of(char))
            total += len(pieces[-1])
            if total > limit:
                break
        return pieces, total

    @staticmethod
    def _cut(pieces: list[str], limit: int) -> str:
        """Join whole pieces that leave room for the cut mark, then add it."""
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
        if Visibility.hides(char):
            return char.encode("unicode_escape").decode("ascii")
        return char
