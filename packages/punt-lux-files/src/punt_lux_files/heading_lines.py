"""Which lines of a markdown text are headings, and the source words of each."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Final, Self, final

__all__ = ["HeadingLines", "Title"]

# What a heading may sit inside: block quotes and list items.
_WRAPPERS: Final = re.compile(r"^(?: {0,3}(?:>[ \t]?|(?:[-*+]|\d{1,9}[.)])[ \t]+))+")
_ATX: Final = re.compile(r" {0,3}#{1,6}(?:[ \t]+|$)(.*?)(?:(?<=[ \t])#+)?[ \t]*")
_FENCE: Final = re.compile(r" {0,3}(`{3,}(?=[^`]*$)|~{3,})")
_UNDERLINE: Final = re.compile(r" {0,3}(?:=+|-+)[ \t]*")
# A blank line or a rule, which ends a paragraph that it does not underline.
_BREAK: Final = re.compile(rf"\s*|{_UNDERLINE.pattern}")
# A line that starts one of these does not start a paragraph.
_BLOCK: Final = re.compile(r" {4}| {0,3}(?:[>|<]|(?:[-*+]|\d{1,9}[.)])[ \t])")
# A quote or a list item that may cut a paragraph short.
_INTERRUPTS: Final = re.compile(r" {0,3}(?:>|(?:[-*+]|1[.)])[ \t]+\S)")
# What fences off the metadata a file may start with.
_MATTER: Final = re.compile(r"---[ \t\r]*")


@dataclass(frozen=True, slots=True)
class Title:
    """A heading as written: the line it starts on and its source words."""

    line: int
    words: str


@final
class _Paragraph:
    """The lines read so far that an underline would make a heading.

    A quote or a list item left open takes the lines that follow it, so they
    start no paragraph of their own.
    """

    _lines: list[str]
    _held: bool  # an item or quote is open
    __slots__ = ("_held", "_lines")

    def __new__(cls) -> Self:
        """Start outside any paragraph, item or quote."""
        self = super().__new__(cls)
        self._lines = []
        self._held = False
        return self

    def take(self, number: int, line: str) -> tuple[Title, ...]:
        """Read line ``number`` and return the heading it completes, if any."""
        if self._lines and _UNDERLINE.fullmatch(line):
            title = Title(number - len(self._lines), "".join(self._lines))
            self._lines = []
            return (title,)
        inner = _WRAPPERS.sub("", line)
        atx = _ATX.fullmatch(inner)
        if atx or _BREAK.fullmatch(line):
            self._lines, self._held = [], False
            return (Title(number, atx[1]),) if atx else ()
        self._join(line, inner)
        return ()

    def _join(self, line: str, inner: str) -> None:
        """Add ``line``, or note the item or quote it opens; ``inner`` is inside."""
        if _INTERRUPTS.match(line) or (not self._lines and inner != line):
            self._lines, self._held = [], bool(inner.strip())
        elif not self._held and (self._lines or not _BLOCK.match(line)):
            self._lines.append(line.strip())


@final
class _Code:
    """The code block or comment the text is inside, and the quote holding it."""

    _closing: re.Pattern[str] | None  # None: outside code and comments
    _quoted: re.Pattern[str]  # the ``>`` marks the open block sits behind
    __slots__ = ("_closing", "_quoted")

    def __new__(cls) -> Self:
        """Start outside any code or comment."""
        self = super().__new__(cls)
        self._closing = None
        self._quoted = re.compile("")
        return self

    def hide(self, line: str) -> str:
        """Return ``line``, blank when it opens, holds or closes code or a comment."""
        if self._closing is not None:
            if marks := self._quoted.match(line):
                if self._closing.search(line[marks.end() :]):
                    self._closing = None
                return ""
            self._closing = None  # the quote ended, and its block with it
        inner = _WRAPPERS.sub("", line)
        self._closing = self._opens(inner)
        if self._closing is None:
            return line
        depth = line[: len(line) - len(inner)].count(">")
        self._quoted = re.compile(rf"(?:[ \t]*>[ \t]?){{{depth}}}")
        return ""

    # None: most lines open nothing.
    @staticmethod
    def _opens(line: str) -> re.Pattern[str] | None:
        """Return what ends the code or comment ``line`` opens; None: it opens none."""
        if fence := _FENCE.match(line):
            mark = fence[1]
            return re.compile(rf"^\s*{mark[0]}{{{len(mark)},}}[ \t]*$")
        if line.lstrip().startswith("<!--") and "-->" not in line:
            return re.compile("-->")
        return None


@final
class HeadingLines:
    """The headings of one text, in order; a ``#`` in code or a comment is none."""

    _lines: tuple[str, ...]
    __slots__ = ("_lines",)

    def __new__(cls, content: str) -> Self:
        """Read ``content``, leaving out the metadata it may start with."""
        self = super().__new__(cls)
        lines = content.split("\n")
        matter = cls._front_matter(lines)
        lines[:matter] = [""] * matter  # blanked, so the numbers stay
        self._lines = tuple(lines)
        return self

    def __iter__(self) -> Iterator[Title]:
        code, paragraph = _Code(), _Paragraph()
        for number, line in enumerate(self._lines, start=1):
            yield from paragraph.take(number, code.hide(line.rstrip("\r")))

    @staticmethod
    def _front_matter(lines: list[str]) -> int:
        """Return the last line of the leading ``---`` block, 0 when there is none."""
        # A blank under the first fence makes it a rule, not metadata.
        if len(lines) < 2 or not _MATTER.fullmatch(lines[0]) or not lines[1].strip():
            return 0
        closings = (
            number
            for number, line in enumerate(lines[1:], start=2)
            if _MATTER.fullmatch(line)
        )
        return next(closings, 0)
