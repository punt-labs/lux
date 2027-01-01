"""The path written in one unbroken run of screen text.

A run holds more than the path: brackets and quotes around it, the call or
Markdown label before it, and the matched line after it. This finds the part
that is the path, with its line and column.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final, Self, final

from punt_lux.display.terminal.path_lead import PathLead
from punt_lux.display.terminal.path_name import PathName
from punt_lux.display.terminal.path_position import PathPosition
from punt_lux.display.terminal.sentence_end import SentenceEnd
from punt_lux.wire.model.path_interaction import PathClicked

__all__ = ["PathMention"]

_LEFT_QUOTES: Final = "\"'\u2018\u201c"
_RIGHT_QUOTES: Final = "\"'\u2019\u201d"
# Private-use characters: the icons a prompt or listing draws beside a path.
_GLYPH: Final = re.compile(r"[\ue000-\uf8ff\U000f0000-\U000ffffd\U00100000-\U0010fffd]")
_UNREAD: Final = "\ufffd"  # stands for text a cell could not give whole
_END: Final = "\x00"  # marks, in a copy of a run, where no path can carry on


@final
@dataclass(frozen=True, slots=True)
class PathMention:
    """A path, and where in its run the text that names it lies."""

    start: int
    stop: int  # just past the last character of the path and its line
    text: str  # what is sent, its line and column as Files reads them

    @classmethod
    def at(
        cls, run: str, pointed: int, before: str, after: str
    ) -> Self | None:  # None: most characters are in no path
        """Return the path in ``run`` covering ``run[pointed]``.

        ``before`` and ``after`` are the characters that broke the run off. A
        private-use glyph ends a path as a space would. A run holding any other
        character that does not print names none: a part of it would name
        another file.
        """
        start, stop = cls._printed(run, pointed)
        found = cls._in_text(
            run[start:stop],
            run[start - 1] if start else before,
            run[stop] if stop < len(run) else after,
        )
        if found is None or not found.start <= pointed - start < found.stop:
            return None
        return cls(start + found.start, start + found.stop, found.text)

    @staticmethod
    def _printed(run: str, pointed: int) -> tuple[int, int]:
        """Return the printed stretch of ``run`` holding ``pointed``, or nothing."""
        if run.isprintable():
            return 0, len(run)
        seen = _GLYPH.sub(_END, run)
        if not seen.replace(_END, "").isprintable() or seen[pointed] == _END:
            return pointed, pointed
        stop = seen.find(_END, pointed)
        return seen.rfind(_END, 0, pointed) + 1, stop if stop >= 0 else len(run)

    @classmethod
    def _in_text(
        cls, text: str, before: str, after: str
    ) -> Self | None:  # None: most text holds no path
        if "://" in text:
            return None  # an address
        start = PathLead(text).length
        rest = SentenceEnd.cut(text[start:])
        if cls._is_shortened(text[: start + len(rest)]):
            return None
        tail = text[start + len(rest) :]
        if cls._is_half_quoted(text[start - 1] if start else before, tail + after):
            return None
        position = PathPosition.read(rest, tail)
        sent = f"{position.name}{position.line}"
        if _UNREAD in sent or not PathName(position.name).is_path():
            return None
        # Dots after a whole file name are the sentence's; after anything else
        # they stand for the rest of the path.
        if cls._is_shortened(tail) and not PathName(position.name).is_known_file():
            return None
        if not PathClicked.accepts(sent):
            return None
        return cls(start, start + position.written, sent)

    @staticmethod
    def _is_shortened(text: str) -> bool:
        return "..." in text or "\u2026" in text

    @staticmethod
    def _is_half_quoted(left: str, right: str) -> bool:
        """Return whether only one end of the run is quoted: part of a longer name."""
        opens = bool(left) and left in _LEFT_QUOTES
        closes = any(char in _RIGHT_QUOTES for char in right)
        return opens != closes
