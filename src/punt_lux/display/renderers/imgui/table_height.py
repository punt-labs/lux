"""TableHeight — size a short table to its rows instead of the whole frame.

A scrolling table asked for the available height fills it, leaving empty rows
under a short table. The caller's request (full height, or full height minus
reserved lines, in ``begin_table``'s outer-size convention) is kept when the rows
need all of it, and replaced by the rows' own height when they need less. A cell
holding several lines makes its row that many lines tall.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

__all__ = ["TableHeight"]


@dataclass(frozen=True, slots=True)
class TableHeight:
    """The measurements needed to decide a table's outer height.

    ``header_height`` is the header row, as tall as its tallest column label.
    ``row_height`` is one single-line row: a text line plus the cell padding above
    and below. ``line_height`` is each further line of a multi-line cell.
    ``slack`` covers the outer border and keeps a scrollbar from appearing when
    the rows fit exactly.
    """

    available: float
    header_height: float
    row_height: float
    line_height: float
    slack: float

    def outer(self, requested: float, rows: tuple[tuple[object, ...], ...]) -> float:
        """Return ``begin_table``'s outer height for ``rows``.

        ``requested`` is ``0`` (take the available height) or negative
        (available minus a reserve). The rows' natural height is the header plus
        every row; when it is smaller than what the request resolves to, the
        natural height wins. With no available height the natural height always
        wins. A table too long to fit is decided from its row count
        alone, so a big grid costs no scan of its cells.
        """
        resolved = self._resolved(requested)
        single_line = self.header_height + len(rows) * self.row_height + self.slack
        if single_line >= resolved:
            return requested
        natural = single_line + self._extra_lines(rows) * self.line_height
        return natural if natural < resolved else requested

    def _resolved(self, requested: float) -> float:
        """Return the height ``requested`` resolves to; unbounded with no room.

        A window still fitting its content offers no height. Then the rows set
        the table's height, and the window grows to hold them.
        """
        if self.available <= 0.0:
            return math.inf
        return self.available + requested if requested < 0.0 else self.available

    @staticmethod
    def _extra_lines(rows: tuple[tuple[object, ...], ...]) -> int:
        """Return the lines the rows hold beyond one each: the tallest cell per row."""
        return sum(
            max((str(cell).count("\n") for cell in row), default=0) for row in rows
        )
