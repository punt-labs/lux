"""TableHeight — size a short table to its rows instead of the whole frame.

A scrolling table asked for the available height fills it, leaving empty rows
under a short table. The caller's request (full height, or full height minus
reserved lines, in ``begin_table``'s outer-size convention) is kept when the rows
need all of it, and replaced by the rows' own height when they need less.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["TableHeight"]


@dataclass(frozen=True, slots=True)
class TableHeight:
    """The measurements needed to decide a table's outer height.

    ``row_height`` is one table row: a text line plus the cell padding above and
    below. ``slack`` covers the outer border and keeps a scrollbar from appearing
    when the rows fit exactly.
    """

    available: float
    row_height: float
    slack: float

    def outer(self, requested: float, row_count: int) -> float:
        """Return ``begin_table``'s outer height for ``row_count`` rows.

        ``requested`` is ``0`` (take the available height) or negative
        (available minus a reserve). The rows' natural height is the header plus
        every row; when it is smaller than what the request resolves to, the
        natural height wins.
        """
        if self.available <= 0.0:
            return requested
        resolved = self.available + requested if requested < 0.0 else self.available
        natural = (row_count + 1) * self.row_height + self.slack
        return natural if natural < resolved else requested
