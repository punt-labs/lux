"""CellEnds -- finish the last line of each markdown table cell as rich_md draws it.

rich_md leaves ImGui told that the next item joins the line it just drew.  A
table cell does not clear that, so the next cell's second line lands below the
previous cell's last line.  rich_md offers no callback at a cell, only one at an
inline tag, so an invisible tag closes every cell of the source.
"""

from __future__ import annotations

import re
from typing import ClassVar, Self, final

from imgui_bundle import imgui
from markdown_it import MarkdownIt

__all__ = ["CellEnds"]


@final
class CellEnds:
    """Mark where each table cell ends, and finish the line when rich_md gets there."""

    _TAG: ClassVar[str] = "lux-cell-end"
    _MARK: ClassVar[str] = f"<{_TAG}></{_TAG}>"
    # Quote and list markers ahead of a row.
    _PREFIX: ClassVar[re.Pattern[str]] = re.compile(r"[\s>]*(?:(?:[-*+]|\d+[.)])\s+)?")
    # What holds a pipe that does not end a cell. Math is here only when the
    # block reads it, or a price would swallow the next cell. A run of ticks or
    # dollars opens only whole, and nothing backtracks into what it has passed.
    _OPAQUE: ClassVar[str] = (
        r"\\.|(?<!(?<!\\)`)(`++)(?:[^`]++|(?!\1(?!`))`++)*+\1(?!`)"
        r"|\[\[[^\[\]]*\]\]|<[^<>]*>"
    )
    _PLAIN: ClassVar[re.Pattern[str]] = re.compile(_OPAQUE + r"|\|")
    _WITH_MATH: ClassVar[re.Pattern[str]] = re.compile(
        _OPAQUE + r"|(?<!(?<!\\)\$)(\$++)(?:[^$]++|(?!\2)\$++)*+\2|\|"
    )
    # A page is marked on the painting thread, and each unclosed run is searched
    # to the end of its row, so a long enough crafted row would freeze the window.
    _LONGEST_ROW: ClassVar[int] = 10_000

    _pipes: re.Pattern[str]
    __slots__ = ("_pipes",)

    def __new__(cls, *, math: bool) -> Self:
        """Read rows as a block with ``math`` formulas on or off reads them."""
        self = super().__new__(cls)
        self._pipes = cls._WITH_MATH if math else cls._PLAIN
        return self

    def marked(self, text: str) -> str:
        """Return ``text`` with every table cell closed by the invisible tag."""
        if "|" not in text:
            return text
        # A parser, so that a table quoted in a code block is left as written.
        # Only its blocks are read, so only the steps up to them run: the pass over
        # each cell's text is slow on crafted cells.
        parser = MarkdownIt("commonmark").enable("table")
        parser.core.ruler.enableOnly(["normalize", "block"])
        tokens = parser.parse(text)
        rows = {t.map[0] for t in tokens if t.type == "tr_open" and t.map}
        lines = text.split("\n")
        for row in rows:
            lines[row] = self._row(lines[row])
        return "\n".join(lines)

    @classmethod
    def reached(cls, tag: str, *_opening: object) -> bool:
        """Finish the drawn line at a cell's end; say whether ``tag`` was that mark."""
        if tag != cls._TAG:
            return False
        # Called for the opening and the closing tag; the second finds nothing to do.
        if imgui.internal.get_current_window().dc.is_same_line:
            imgui.dummy(imgui.ImVec2(0.0, 0.0))
        return True

    def _row(self, line: str) -> str:
        """Return one row's source with the tag after the text of each of its cells."""
        if len(line) > self._LONGEST_ROW:
            return line
        prefix = self._PREFIX.match(line)
        start = prefix.end() if prefix else 0
        ends = [
            found.start()
            for found in self._pipes.finditer(line, start)
            if found.group() == "|" and found.start() > start
        ]
        if not line.rstrip().endswith("|"):
            ends.append(len(line.rstrip()))
        # Joined once: rebuilding the line at each end costs the square of its cells.
        pieces: list[str] = []
        done = 0
        for end in ends:
            cell = line[done:end]
            text = cell.rstrip()
            pieces += (text, self._MARK, cell[len(text) :])
            done = end
        pieces.append(line[done:])
        return "".join(pieces)
