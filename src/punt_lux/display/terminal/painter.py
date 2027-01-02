"""Draw a ``RenderState`` into the current ImGui window's draw list.

Pure drawing: no input, no terminal mutation. The grid geometry
(``CellGrid``) is computed once per frame by the view and passed in, so the
painter, the mouse code and the cursor all agree on where a cell is
(ADR-0005).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from math import ceil, floor, pi
from typing import Self

from imgui_bundle import ImVec2, imgui

from punt_lux.display.terminal.cell_text import CellText
from punt_lux.display.terminal.model import RGB, Placement, Rect, Row, Run
from punt_lux.display.terminal.render_state import RenderState
from punt_lux.terminal.colours import TerminalColours

__all__ = ["CellGrid", "Painter", "rgba"]


def rgba(color: RGB, alpha: int = 0xFF) -> int:
    """Pack an RGB colour into ImGui's ABGR ``ImU32``."""
    r, g, b = color
    return (alpha << 24) | (b << 16) | (g << 8) | r


@dataclass(frozen=True, slots=True)
class CellGrid:
    """Where the grid is on screen this frame, in pixels."""

    origin: ImVec2
    cell_w: float
    cell_h: float
    pixel_scale: float = 1.0  # device pixels per screen unit

    @classmethod
    def for_current_font(cls, origin: ImVec2) -> CellGrid:
        """Measure the cell from the font ImGui is using right now.

        Uses the glyph's real advance, not ``calc_text_size``: ImGui rounds text
        sizes up to whole pixels, while an advance is whole only in device
        pixels. A cell of 9.5 px on a dense screen would measure as 10 px, and the
        cursor and run starts would drift from the text by half a pixel a column.
        """
        size = imgui.get_font_size()
        glyph = imgui.get_font().get_font_baked(size).find_glyph(ord("M"))
        return cls(
            origin,
            glyph.advance_x,
            imgui.get_text_line_height(),
            imgui.get_io().display_framebuffer_scale.x,
        )

    def cell_at(self, x: float, y: float, cols: int, rows: int) -> tuple[int, int]:
        """Find the grid cell beneath the point, clamped to the grid."""
        col = floor((x - self.origin.x) / self.cell_w)
        row = floor((y - self.origin.y) / self.cell_h)
        # The painted edge may have snapped to either side of the nominal
        # edge. Resolve against the same two corners used by rects().
        low, high = self.on_pixel(col, row), self.on_pixel(col + 1, row + 1)
        col += int(x >= high.x) - int(x < low.x)
        row += int(y >= high.y) - int(y < low.y)
        return min(cols - 1, max(0, col)), min(rows - 1, max(0, row))

    def top_left(self, col: float, row: float) -> ImVec2:
        return ImVec2(
            self.origin.x + col * self.cell_w, self.origin.y + row * self.cell_h
        )

    def whole_cells(self, low: ImVec2, high: ImVec2) -> tuple[range, range]:
        """Return the columns and the rows that lie wholly between two corners."""
        slack = 0.01  # positions are summed in floats
        first = self.origin
        return (
            range(
                ceil((low.x - first.x) / self.cell_w - slack),
                floor((high.x - first.x) / self.cell_w + slack),
            ),
            range(
                ceil((low.y - first.y) / self.cell_h - slack),
                floor((high.y - first.y) / self.cell_h + slack),
            ),
        )

    def on_pixel(self, col: float, row: float) -> ImVec2:
        """Return ``top_left`` moved to the nearest device pixel."""
        at, scale = self.top_left(col, row), self.pixel_scale
        return ImVec2(
            floor(at.x * scale + 0.5) / scale, floor(at.y * scale + 0.5) / scale
        )

    def placement(self, row: int) -> Placement:
        """Return everything that decides where ``row``'s rectangles land."""
        x, y = self.origin.x, self.origin.y
        return (x, y, self.cell_w, self.cell_h, self.pixel_scale, row)

    def rects(self, line: Row, row: int) -> list[Rect]:
        """Return the backgrounds, box lines and blocks of ``line`` to fill.

        Snapping costs more than drawing, so the result is kept with the row
        and reused until the grid moves.
        """
        at = self.placement(row)
        if line.snapped_at != at:
            rects = [
                (
                    self.on_pixel(span.x, row),
                    self.on_pixel(span.x + span.ncells, row + 1),
                    rgba(span.color),
                )
                for span in line.bgs
            ]
            for run in line.runs:
                rects += self._fills(run, row)
            line.snapped_at, line.snapped = at, rects
        return line.snapped

    def _fills(self, run: Run, row: int) -> list[Rect]:
        """Return the rectangles of ``run``, edges on device pixels.

        An edge inside a cell can fall between pixels; snapping gives the two
        shapes that share it the same pixel.
        """
        x, y, w, h = self.origin.x, self.origin.y, self.cell_w, self.cell_h
        scale, ink = self.pixel_scale, rgba(run.fg, 0)
        stroke = max(1, round(h / 15))  # one pixel at the desktop's 100%
        return [
            (
                ImVec2(
                    floor((x + left * w + dl0 * stroke) * scale + 0.5) / scale,
                    floor((y + (row + top) * h + dt * stroke) * scale + 0.5) / scale,
                ),
                ImVec2(
                    floor((x + right * w + dr * stroke) * scale + 0.5) / scale,
                    floor((y + (row + bottom) * h + db * stroke) * scale + 0.5) / scale,
                ),
                ink | alpha << 24,
            )
            for left, dl0, top, dt, right, dr, bottom, db, alpha in run.fills
        ]

    def stroke(self, dl: imgui.ImDrawList, run: Run, row: int) -> None:
        """Stroke the rounded corners of ``run`` from one cell edge to the next.

        The centre lines are those of the straight lines ``fill`` paints. Each
        curve stops a pixel short of the side edge: a stroke that ends on the
        curve itself has a tilted cap, which juts past the edge.
        """
        width = max(1, round(self.cell_h / 15))
        half = width / 2
        for col, dx, dy in run.arcs:
            at = self.top_left(col + 0.5, row + 0.5)
            x, y = (
                (floor((v - half) * self.pixel_scale + 0.5) / self.pixel_scale) + half
                for v in (at.x, at.y)
            )
            left = self.on_pixel(col, row).x
            right = self.on_pixel(col + 1, row).x
            radius = min(x - left, right - x) - 1 / self.pixel_scale
            start = pi if dx > 0 else 0.0
            end = -dy * pi / 2 + (2 * pi if dx > 0 and dy > 0 else 0.0)
            dl.path_line_to(ImVec2(x, self.on_pixel(col, row + (dy + 1) / 2).y))
            dl.path_arc_to(ImVec2(x + dx * radius, y + dy * radius), radius, start, end)
            dl.path_line_to(ImVec2(right if dx > 0 else left, y))
            dl.path_stroke(rgba(run.fg), width)


class Painter:
    """Replays the cached rows with the selection tint, then the cursor."""

    _colours: TerminalColours
    _cell_text: CellText
    __slots__ = ("_cell_text", "_colours")

    def __new__(cls, colours: TerminalColours) -> Self:
        self = super().__new__(cls)
        self._colours = colours
        self._cell_text = CellText()
        return self

    def paint(self, state: RenderState, grid: CellGrid, *, focused: bool) -> None:
        dl = imgui.get_window_draw_list()
        self._fill_window(dl, state.bg)
        tint = rgba(self._colours.selection, self._colours.selection_alpha)
        for y, row in enumerate(state.rows):
            self._quads(dl, grid.rects(row, y))  # under the tint
            for run in row.runs:
                if run.arcs:
                    grid.stroke(dl, run, y)
            if (sel := state.selection.get(y)) is not None:
                x0, x1 = sel
                corner = grid.on_pixel(x1 + 1, y + 1)
                self._quads(dl, [(grid.on_pixel(x0, y), corner, tint)])
            for run in row.runs:
                at = grid.top_left(run.x, y)
                self._cell_text.draw(dl, grid.cell_w, at, rgba(run.fg), run)
                self._underline(dl, grid, run, y)
        self._cursor(dl, state, grid, focused=focused)

    @staticmethod
    def underline_cells(
        grid: CellGrid, rows: Sequence[Row], spans: Iterable[tuple[int, int, int]]
    ) -> None:
        """Underline each ``(row, first, last)`` span in the colour of its text."""
        for row, first, last in spans:
            if not 0 <= row < len(rows):
                continue
            dl = imgui.get_window_draw_list()
            base = grid.top_left(0, row + 1).y - 1
            for run in rows[row].runs:
                low, high = max(run.x, first), min(run.x + run.ncells, last + 1)
                if low < high:
                    left, right = grid.top_left(low, row), grid.top_left(high, row)
                    ends = ImVec2(left.x, base), ImVec2(right.x, base)
                    dl.add_line(*ends, rgba(run.fg))

    @staticmethod
    def _underline(dl: imgui.ImDrawList, grid: CellGrid, run: Run, row: int) -> None:
        if not run.underline:
            return
        pos = grid.top_left(run.x, row)
        base = pos.y + grid.cell_h - 1
        end = pos.x + run.ncells * grid.cell_w
        dl.add_line(ImVec2(pos.x, base), ImVec2(end, base), rgba(run.fg))

    @staticmethod
    def _fill_window(dl: imgui.ImDrawList, bg: RGB) -> None:
        """Paint the whole child, so the terminal's extent is visible."""
        pos, size = imgui.get_window_pos(), imgui.get_window_size()
        dl.add_rect_filled(pos, ImVec2(pos.x + size.x, pos.y + size.y), rgba(bg))

    @staticmethod
    def _quads(dl: imgui.ImDrawList, rects: list[Rect]) -> None:
        """Fill ``rects`` as bare quads.

        ``add_rect_filled`` anti-aliases a corner between logical pixels, which
        is where device pixels are on a dense display.
        """
        dl.prim_reserve(6 * len(rects), 4 * len(rects))
        for a, b, ink in rects:
            dl.prim_rect(a, b, ink)

    @staticmethod
    def _cursor(
        dl: imgui.ImDrawList, state: RenderState, grid: CellGrid, *, focused: bool
    ) -> None:
        cursor = state.cursor
        if not cursor.visible:
            return
        tl = grid.top_left(*cursor.cell)
        w, h = grid.cell_w, grid.cell_h
        colour, shape = cursor.colour, cursor.shape
        col = rgba(colour, 0xC0)
        if not focused or shape == "hollow":
            dl.add_rect(tl, ImVec2(tl.x + w, tl.y + h), col)  # unfocused: outline
        elif shape == "bar":
            dl.add_rect_filled(tl, ImVec2(tl.x + 2, tl.y + h), col)
        elif shape == "underline":
            dl.add_rect_filled(
                ImVec2(tl.x, tl.y + h - 2), ImVec2(tl.x + w, tl.y + h), col
            )
        else:
            dl.add_rect_filled(tl, ImVec2(tl.x + w, tl.y + h), rgba(colour, 0x90))
