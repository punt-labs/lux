"""The web link under one cell of a terminal's screen.

Screen text is program output, so it is untrusted: ``LinkTarget`` alone says
what a browser may be given. Cells are read one by one only for the link under
the pointer, so a long screen or scrollback costs nothing more.
"""

from __future__ import annotations

import itertools
import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Final, Literal, Self, final

from punt_lux.display.link_target import LinkTarget
from punt_lux.display.terminal.screen_glyphs import (
    BREAK,
    REACH,
    CellSpan,
    ScreenGlyph,
    ScreenGlyphs,
)
from punt_lux.display.terminal.screen_path import ScreenPath
from punt_lux.display.terminal.sentence_end import SentenceEnd
from punt_lux.display.terminal.viewport import Viewport
from punt_lux.terminal.ffi import Terminal

__all__ = ["ScreenLink", "ScreenLinks"]

# What a lookup may find: web links alone, or file paths as well.
type Sought = Literal["web", "web_and_paths"]

_SCHEME: Final = re.compile(r"https?://", re.IGNORECASE)
# Stands for text a cell could not give whole, so an address holding it is altered.
_UNREAD: Final = "\ufffd"
_SCHEME_TAIL: Final = len("https://") - 1  # cells a scheme runs past its first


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
        glyphs = ScreenGlyphs(term)
        glyph = glyphs.at(*cell)
        if glyph.target:
            run = glyphs.run(glyph, lambda other: other.target == glyph.target)
            return cls._to(glyph.target, run)
        if not (glyph.width and glyph.is_address_text):
            return None
        if not cls._may_hold_address(glyphs, glyph):
            return None
        run = glyphs.run(glyph, lambda other: other.is_address_text)
        return cls._in_text(run, run.index(glyph))

    @staticmethod
    def _may_hold_address(glyphs: ScreenGlyphs, glyph: ScreenGlyph) -> bool:
        """Return whether a scheme is near enough to start an address at ``glyph``.

        The text before is read in one call, so a long run that names no scheme
        costs no walk of its cells.
        """
        before = glyphs.text_to(glyph, REACH)
        ahead = itertools.islice(
            glyphs.following(glyph, lambda other: other.is_address_text), _SCHEME_TAIL
        )
        near = BREAK.split(before)[-1] + "".join(g.text for g in ahead)
        return _SCHEME.search(near) is not None

    @classmethod
    def _in_text(
        cls, run: list[ScreenGlyph], pointed: int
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
            address = SentenceEnd.cut(cls._unquoted(text, found.start()))
            yield range(found.start(), found.start() + len(address))
            end = max(found.end(), found.start() + len(address))

    @classmethod
    def _to(
        cls, href: str, run: list[ScreenGlyph]
    ) -> ScreenLink | None:  # None: nothing a browser may be given
        if _UNREAD in href:
            return None
        try:
            url = LinkTarget(href).browser_url()
        except ValueError:
            return None
        return cls(url, ScreenGlyph.spans(run))

    @staticmethod
    def _unquoted(text: str, start: int) -> str:
        """Return the text from ``start``, cut at the quote that closes it.

        A ``'`` is legal in an address, so it ends one only where one opened it.
        """
        rest = text[start:]
        return rest.partition("'")[0] if text[:start].endswith("'") else rest


@final
class ScreenLinks:
    """One screen's links, each looked up once until the screen changes."""

    _term: Terminal
    # The last screen cell looked up and its link, held until the screen changes.
    _found: dict[tuple[tuple[int, int], Sought], ScreenLink | ScreenPath | None]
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
        self, cell: tuple[int, int], sought: Sought = "web"
    ) -> ScreenLink | ScreenPath | None:  # None: most cells hold no link
        """Return the link covering a cell of the viewport; a web address wins."""
        if not Viewport(self._term).holds(cell):
            return None
        col, row = cell
        on_screen = col, row + self.top
        key = on_screen, sought
        if key not in self._found:
            found: ScreenLink | ScreenPath | None = ScreenLink.at(self._term, on_screen)
            if found is None and sought == "web_and_paths":
                found = ScreenPath.at(self._term, on_screen)
            self._found = {key: found}
        return self._found[key]

    def forget(self) -> None:
        """Drop what was found: the screen it was read from has changed."""
        self._found.clear()
