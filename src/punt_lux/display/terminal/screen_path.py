"""The file path under one cell of a terminal's screen.

Screen text is program output, so it is untrusted: the Hub and Files decide
what a path may open. A run of text is judged from two reads, and its cells are
walked only when a character may take other than one of them.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from typing import Final, final

from punt_lux.display.terminal.path_mention import PathMention
from punt_lux.display.terminal.screen_glyphs import (
    CellSpan,
    ScreenGlyph,
    ScreenGlyphs,
)
from punt_lux.terminal.ffi import Terminal

__all__ = ["ScreenPath"]

# A path holds 1024 characters; the rest is room for what is written around it.
_REACH: Final = 1100


@final
@dataclass(frozen=True, slots=True)
class ScreenPath:
    """A path written on the screen, and the cells that show it."""

    text: str  # as written, its line and column included
    spans: tuple[CellSpan, ...]

    def in_view(self, top: int) -> tuple[CellSpan, ...]:
        """Return the spans by viewport row, ``top`` rows of scrollback above it."""
        return tuple((row - top, x0, x1) for row, x0, x1 in self.spans)

    @classmethod
    def at(
        cls, term: Terminal, cell: tuple[int, int]
    ) -> ScreenPath | None:  # None: most cells hold no path
        """Return the path covering ``cell``, its row counted from scrollback's top."""
        glyphs = ScreenGlyphs(term)
        glyph = glyphs.at(*cell)
        if not (glyph.width and glyph.is_address_text):
            return None
        read = glyphs.unbroken(glyph, _REACH)
        if read is None:
            return None  # the pointer is further in than any path reaches
        found = PathMention.at(read.text, read.pointed, read.before, read.after)
        if found is None:
            return None
        # ASCII is one character to a cell, so where it lies is arithmetic.
        if read.text.isascii():
            back, length = read.pointed - found.start, found.stop - found.start
            if (spans := glyphs.plain_spans(glyph, back, length)) is not None:
                return cls(found.text, spans)
        return cls._walked(glyphs, glyph)

    @classmethod
    def _walked(
        cls, glyphs: ScreenGlyphs, glyph: ScreenGlyph
    ) -> ScreenPath | None:  # None: the pointed character is outside any path
        """Return the path by reading the run around ``glyph`` cell by cell."""
        run = glyphs.run(glyph, lambda other: other.is_address_text, _REACH)
        offsets = list(itertools.accumulate((len(g.text) for g in run), initial=0))
        found = PathMention.at(
            "".join(g.text for g in run), offsets[run.index(glyph)], *glyphs.beside(run)
        )
        if found is None:
            return None
        covered = [
            g
            for g, at in zip(run, offsets, strict=False)
            if found.start <= at < found.stop
        ]
        return cls(found.text, ScreenGlyph.spans(covered))
