"""Resolved terminal cell attributes shared by the decoder and painter."""

from __future__ import annotations

from dataclasses import dataclass

from punt_lux.display.terminal.legible_text import LegibleText

type RGB = tuple[int, int, int]


@dataclass(frozen=True, slots=True)
class CellStyle:
    """The visual attributes a run shares, with colours already resolved."""

    graphic_fg: RGB  # as asked, for glyphs whose colour is the content
    behind: RGB  # what the text is drawn on
    bg: RGB | None  # None: the terminal's default background
    bold: bool = False
    italic: bool = False
    underline: bool = False
    invisible: bool = False

    @property
    def fg(self) -> RGB:
        """Return the colour text is drawn in: the one asked for, kept readable.

        Worked out when read, so a cell of only graphics never pays for it.
        """
        return LegibleText.colour_for(self.graphic_fg, self.behind)
