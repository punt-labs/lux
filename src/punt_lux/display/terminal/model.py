r"""Plain data the row builder produces and the painter consumes.

A ``Row`` is one terminal line, already reduced to what drawing needs:
text ``Run``\\ s (consecutive cells sharing a style, drawn with one
``add_text`` call) and background ``BgSpan``\\ s (consecutive cells sharing a
non-default background, drawn with one rectangle). Rows are rebuilt only when
Ghostty marks them dirty, so this is also the render cache.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

__all__ = ["RGB", "BgSpan", "CellStyle", "Row", "Run"]

from punt_lux.display.terminal.cell_style import RGB, CellStyle

if TYPE_CHECKING:
    from imgui_bundle import ImVec2

    from punt_lux.display.terminal.block_element import Fill
    from punt_lux.display.terminal.line_element import Arc

# Grid origin, cell size, pixel scale and row; and a rectangle's corners and ink.
type Placement = tuple[float, float, float, float, float, int]
type Rect = tuple[ImVec2, ImVec2, int]


@dataclass(slots=True)
class Run:
    """Consecutive cells drawn alike: text in one call, or block characters.

    ``ncells`` can differ from ``len(text)``: a wide (CJK/emoji) glyph is one
    character in two cells, and a grapheme cluster is several code points in
    one or two cells. Such runs are always a single glyph.
    """

    x: int  # first column
    text: str
    ncells: int
    fg: RGB
    bold: bool = False
    italic: bool = False
    underline: bool = False
    wide: bool = False
    fills: tuple[Fill, ...] = ()  # painted characters are these, not glyphs
    arcs: tuple[Arc, ...] = ()

    @property
    def painted(self) -> bool:
        """Whether these cells are painted from the cell, not drawn as glyphs."""
        return bool(self.fills or self.arcs)


@dataclass(slots=True)
class BgSpan:
    """Consecutive cells sharing one non-default background colour."""

    x: int
    ncells: int
    color: RGB


@dataclass(slots=True)
class Row:
    """One terminal line, reduced to text runs and background spans."""

    runs: list[Run]
    bgs: list[BgSpan]
    # The rectangles of this row where they were last painted, and that place.
    snapped_at: Placement | None = None
    snapped: list[Rect] = field(default_factory=list[Rect])
