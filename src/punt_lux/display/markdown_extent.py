"""How wide the content of a markdown block wants to be, estimated from its source."""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterable
from functools import cache
from typing import ClassVar, final

__all__ = ["MarkdownExtent"]

# What is drawn is the text: link targets, wikilink brackets, emphasis and code
# marks and tags take no width of their own.
_LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
_WIKI = re.compile(r"!?\[\[([^\]|]*)(?:\|([^\]]*))?\]\]")
_MARKS = re.compile(
    r"[*_`~=]+|</?[a-zA-Z][^>]*>|^\s*(?:[-*+]|\d+\.)\s+|^\s*>+\s*|^#+\s*"
)
_RULE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")


@final
class MarkdownExtent:
    """The widest thing a block has to draw, in ems of the body face.

    Prose wraps, so its longest source line is what it would like. A table wants
    each column's widest cell plus the cell padding. A code block wants its
    longest line at the monospace advance plus the line-number gutter. Nothing
    here touches ImGui: the result is worked out once per distinct source.
    """

    PROSE_EMS: ClassVar[float] = 0.47
    CODE_EMS: ClassVar[float] = 0.62
    # A cell's text is as wide as prose, and the bold header face is wider still;
    # a column must fit its widest cell on one line.
    CELL_EMS: ClassVar[float] = 0.56
    CELL_PADDING_EMS: ClassVar[float] = 1.3
    GUTTER_EXTRA_CHARS: ClassVar[int] = 3
    DELIMITERS: ClassVar[dict[str, str]] = {"csv": ",", "tsv": "\t"}

    __slots__ = ()

    @staticmethod
    @cache
    def of(content: str) -> float:
        """Return the width, in ems, the widest block of ``content`` asks for."""
        widest = 0.0
        prose: list[str] = []
        lines = content.splitlines()
        index = 0
        while index < len(lines):
            line = lines[index]
            if line.lstrip().startswith("```"):
                body, index = MarkdownExtent._fenced(lines, index)
                widest = max(widest, MarkdownExtent._block(line, body))
            elif (
                "|" in line and index + 1 < len(lines) and _RULE.match(lines[index + 1])
            ):
                rows, index = MarkdownExtent._pipe_rows(lines, index)
                widest = max(widest, MarkdownExtent._table(rows))
            else:
                prose.append(line)
                index += 1
        return max(widest, MarkdownExtent._prose(prose))

    @staticmethod
    def _fenced(lines: list[str], start: int) -> tuple[list[str], int]:
        """Return the lines inside the fence at ``start`` and the next index."""
        index = start + 1
        body: list[str] = []
        while index < len(lines) and not lines[index].lstrip().startswith("```"):
            body.append(lines[index])
            index += 1
        return body, index + 1

    @staticmethod
    def _pipe_rows(lines: list[str], start: int) -> tuple[list[list[str]], int]:
        """Return the cells of the pipe table at ``start`` and the next index."""
        rows: list[list[str]] = []
        index = start
        while index < len(lines) and "|" in lines[index]:
            if not _RULE.match(lines[index]):
                cells = lines[index].strip().strip("|").split("|")
                rows.append([cell.strip() for cell in cells])
            index += 1
        return rows, index

    @classmethod
    def _block(cls, fence: str, body: list[str]) -> float:
        kind = fence.lstrip().removeprefix("```").strip().split(" ")[0].lower()
        delimiter = cls.DELIMITERS.get(kind)
        if delimiter is not None:
            try:
                return cls._table(
                    list(csv.reader(io.StringIO("\n".join(body)), delimiter=delimiter))
                )
            except csv.Error:
                pass
        longest = max(map(len, body), default=0)
        gutter = len(str(len(body))) + cls.GUTTER_EXTRA_CHARS
        return (longest + gutter) * cls.CODE_EMS

    @classmethod
    def _table(cls, rows: list[list[str]]) -> float:
        columns = max(map(len, rows), default=0)
        return cls.columns_ems(
            max((len(row[c]) for row in rows if c < len(row)), default=0)
            for c in range(columns)
        )

    @classmethod
    def columns_ems(cls, widest: Iterable[int]) -> float:
        """Return the width, in ems, of columns whose widest cells are this long."""
        return sum(w * cls.CELL_EMS + cls.CELL_PADDING_EMS for w in widest)

    @staticmethod
    def _drawn(line: str) -> str:
        """Return the text of ``line`` as drawn, without its markup."""
        plain = _LINK.sub(r"\1", line)
        plain = _WIKI.sub(lambda m: m.group(2) or m.group(1), plain)
        return _MARKS.sub("", plain).strip()

    @classmethod
    def _prose(cls, lines: list[str]) -> float:
        """Return the width of the longest paragraph, its lines run together."""
        longest = 0
        current = 0
        for line in lines:
            starts_block = line.strip().startswith(("#", "-", "*", ">", "1."))
            text = cls._drawn(line)
            current = len(text) if starts_block or not text else current + 1 + len(text)
            longest = max(longest, current)
        return longest * cls.PROSE_EMS
