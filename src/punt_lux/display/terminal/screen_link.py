"""The web link under one cell of a terminal's screen.

Screen text is program output, so it is untrusted: ``LinkTarget`` alone says
what a browser may be given. Cells are read one by one only for the link under
the pointer, so a long screen or scrollback costs nothing more.
"""

from __future__ import annotations

import itertools
import re
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from operator import attrgetter
from typing import Final, Self, final

from punt_lux.display.link_target import LinkTarget
from punt_lux.display.terminal.viewport import Viewport
from punt_lux.terminal.ffi import Terminal
from punt_lux.terminal.ffi_screen_cells import ScreenCells

__all__ = ["CellSpan", "ScreenLink", "ScreenLinks"]

# A row counted from the top of scrollback, then its first and last column.
type CellSpan = tuple[int, int, int]

# White space and controls end an address, and so do the quotes and angle
# brackets written around one and the bars and box lines drawn beside one.
_BREAK: Final = re.compile(
    r'[\s\x00-\x1f<>"`|\u00ab\u00bb\u2018\u201c\u201d\u2500-\u259f]'
)
_SCHEME: Final = re.compile(r"https?://", re.IGNORECASE)
_SENTENCE: Final = ".,;:!?'*\u2019\u2026\u3002"
# Stands for text a cell could not give whole, so an address holding it is altered.
_UNREAD: Final = "\ufffd"
_OPENERS: Final = {")": "(", "]": "[", "}": "{"}
_SCHEME_TAIL: Final = len("https://") - 1  # cells a scheme runs past its first
_REACH: Final = 2049  # cells read each way: one more than a browser URL may hold


@dataclass(frozen=True, slots=True)
class _Glyph:
    """One character on the screen: a wide one covers two cells."""

    col: int
    row: int
    width: int  # zero for the cell left blank before a wrapped wide character
    text: str
    target: str  # the OSC 8 link it carries, or empty

    @property
    def is_address_text(self) -> bool:
        return not self.target and not _BREAK.search(self.text)


@final
class _Glyphs:
    """The characters of one screen, read across soft-wrapped rows."""

    _cells: ScreenCells
    _cols: int
    _rows: int

    def __new__(cls, term: Terminal) -> Self:
        self = super().__new__(cls)
        self._cells = ScreenCells(term)
        self._cols = self._cells.cols
        self._rows = self._cells.rows
        return self

    def at(self, col: int, row: int) -> _Glyph:
        """Return the character covering a cell."""
        cell = self._cells.read(col, row)
        if cell.width == "tail":
            return self.at(col - 1, row)
        if cell.width == "head":
            return _Glyph(col, row, 0, "", "")
        width = 2 if cell.width == "wide" else 1
        return _Glyph(col, row, width, cell.text, cell.target)

    def may_hold_address(self, glyph: _Glyph) -> bool:
        """Return whether a scheme is near enough to start an address at ``glyph``.

        The text before is read in one call, so a long run that names no scheme
        costs no walk of its cells.
        """
        first = max(0, glyph.row * self._cols + glyph.col - _REACH)
        row, col = divmod(first, self._cols)
        before = self._cells.text((col, row), (glyph.col, glyph.row))
        tail = itertools.islice(self._walk_text(glyph), _SCHEME_TAIL)
        near = _BREAK.split(before)[-1] + "".join(g.text for g in tail)
        return _SCHEME.search(near) is not None

    def run(self, glyph: _Glyph, belongs: Callable[[_Glyph], bool]) -> list[_Glyph]:
        """Return the unbroken run around ``glyph`` of characters that belong."""
        before = list(self._walk(glyph, self._before, belongs))
        return [
            *reversed(before),
            glyph,
            *self._walk(glyph, self._after, belongs),
        ]

    def _walk_text(self, glyph: _Glyph) -> Iterator[_Glyph]:
        return self._walk(glyph, self._after, lambda other: other.is_address_text)

    @staticmethod
    def _walk(
        glyph: _Glyph,
        step: Callable[[_Glyph], _Glyph | None],  # None: the line ends there
        belongs: Callable[[_Glyph], bool],
    ) -> Iterator[_Glyph]:
        here, found = step(glyph), 0
        while here is not None and found < _REACH:
            if here.width:
                if not belongs(here):
                    return
                yield here
                found += 1
            here = step(here)

    def _before(self, glyph: _Glyph) -> _Glyph | None:  # None: the line starts here
        if glyph.col:
            return self.at(glyph.col - 1, glyph.row)
        if glyph.row and self._cells.continues(glyph.row):
            return self.at(self._cols - 1, glyph.row - 1)
        return None

    def _after(self, glyph: _Glyph) -> _Glyph | None:  # None: the line ends here
        col = glyph.col + max(glyph.width, 1)
        if col < self._cols:
            return self.at(col, glyph.row)
        # A scroll region can leave the last row flagged as wrapping.
        if glyph.row + 1 < self._rows and self._cells.wraps(glyph.row):
            return self.at(0, glyph.row + 1)
        return None


@dataclass(frozen=True, slots=True)
class ScreenLink:
    """A web address a browser may be given, and the cells that show it."""

    url: str
    spans: tuple[CellSpan, ...]

    def in_view(self, top: int) -> tuple[CellSpan, ...]:
        """Return the spans by viewport row, ``top`` rows of scrollback above it."""
        return tuple((row - top, x0, x1) for row, x0, x1 in self.spans)

    @classmethod
    def at(
        cls, term: Terminal, cell: tuple[int, int]
    ) -> ScreenLink | None:  # None: most cells hold no link
        """Return the link covering ``cell``, its row counted from scrollback's top.

        An OSC 8 link answers for its cells whatever their text says.
        """
        glyphs = _Glyphs(term)
        glyph = glyphs.at(*cell)
        if glyph.target:
            run = glyphs.run(glyph, lambda other: other.target == glyph.target)
            return cls._to(glyph.target, run)
        if not (glyph.width and glyph.is_address_text):
            return None
        if not glyphs.may_hold_address(glyph):
            return None
        run = glyphs.run(glyph, lambda other: other.is_address_text)
        return cls._in_text(run, run.index(glyph))

    @classmethod
    def _in_text(
        cls, run: list[_Glyph], pointed: int
    ) -> ScreenLink | None:  # None: the pointed character is outside any address
        """Return the address written in ``run`` that covers ``run[pointed]``."""
        text = "".join(glyph.text for glyph in run)
        offsets = list(itertools.accumulate((len(g.text) for g in run), initial=0))
        for covered in cls._addresses(text):
            if offsets[pointed] in covered:
                return cls._to(
                    text[covered.start : covered.stop],
                    [g for g, at in zip(run, offsets, strict=False) if at in covered],
                )
        return None

    @classmethod
    def _addresses(cls, text: str) -> Iterator[range]:
        """Yield where each address written in ``text`` starts and ends."""
        end = 0
        while found := _SCHEME.search(text, end):
            address = cls._without_sentence(cls._unquoted(text, found.start()))
            yield range(found.start(), found.start() + len(address))
            end = max(found.end(), found.start() + len(address))

    @classmethod
    def _to(
        cls, href: str, run: list[_Glyph]
    ) -> ScreenLink | None:  # None: nothing a browser may be given
        if _UNREAD in href:
            return None
        try:
            url = LinkTarget(href).browser_url()
        except ValueError:
            return None
        spans = tuple(
            (row, line[0].col, line[-1].col + line[-1].width - 1)
            for row, line in (
                (row, list(group))
                for row, group in itertools.groupby(run, attrgetter("row"))
            )
        )
        return cls(url, spans)

    @staticmethod
    def _unquoted(text: str, start: int) -> str:
        """Return the text from ``start``, cut at the quote that closes it.

        A ``'`` is legal in an address, so it ends one only where one opened it.
        """
        rest = text[start:]
        return rest.partition("'")[0] if text[:start].endswith("'") else rest

    @staticmethod
    def _without_sentence(address: str) -> str:
        """Cut what the sentence around an address owns.

        The address ends at the first closing bracket it did not open, and any
        punctuation left at its end belongs to the sentence too.
        """
        opened: Counter[str] = Counter()
        for end, char in enumerate(address):
            if char in _OPENERS.values():
                opened[char] += 1
            elif opener := _OPENERS.get(char):
                if not opened[opener]:
                    return address[:end].rstrip(_SENTENCE)
                opened[opener] -= 1
        return address.rstrip(_SENTENCE)


@final
class ScreenLinks:
    """One screen's links, each looked up once until the screen changes."""

    _term: Terminal
    # The last screen cell looked up and its link, held until the screen changes.
    _found: dict[tuple[int, int], ScreenLink | None]
    __slots__ = ("_found", "_term")

    def __new__(cls, term: Terminal) -> Self:
        self = super().__new__(cls)
        self._term = term
        self._found = {}
        return self

    @property
    def top(self) -> int:
        """Rows of scrollback above the viewport."""
        return Viewport(self._term).top

    def at(
        self, cell: tuple[int, int]
    ) -> ScreenLink | None:  # None: most cells hold no link
        """Return the link covering a cell of the viewport."""
        if not Viewport(self._term).holds(cell):
            return None
        col, row = cell
        on_screen = col, row + self.top
        if on_screen not in self._found:
            self._found = {on_screen: ScreenLink.at(self._term, on_screen)}
        return self._found[on_screen]

    def forget(self) -> None:
        """Drop what was found: the screen it was read from has changed."""
        self._found.clear()
