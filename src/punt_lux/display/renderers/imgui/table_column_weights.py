"""Content-proportioned column stretch weights — pure, testable.

A grid with uniform stretch weights makes narrow columns (an id, a status) as
wide as long ones (a title), so the user resizes by hand. This derives a stretch
weight per column from the widest cell text in it (header included), clamped so
one very long value cannot starve the others and an empty column still gets a
usable share. The scan is bounded to a row sample so column setup stays cheap at
grid scale — it does not reintroduce the per-frame O(rows) cost the list clipper
removed from painting.
"""

from __future__ import annotations

from typing import Self, final

__all__ = ["ColumnWeights"]

_MIN_WEIGHT = 4.0  # a short column still gets a usable share
_MAX_WEIGHT = 40.0  # cap so one long cell cannot starve the rest
_SAMPLE_ROWS = 200  # bound the scan; representative without an O(rows) sweep


@final
class ColumnWeights:
    """Derive per-column stretch weights from cell content."""

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    def for_content(
        self,
        columns: tuple[str, ...],
        rows: tuple[tuple[object, ...], ...],
    ) -> tuple[float, ...]:
        """Return one clamped stretch weight per column, widest-text proportioned.

        The weight is the longest rendered text in the column — its header and up
        to ``_SAMPLE_ROWS`` cells — clamped to ``[_MIN_WEIGHT, _MAX_WEIGHT]``. A
        ragged row shorter than the column contributes nothing.
        """
        return tuple(
            self._clamp(len(text)) for text in self.widest_texts(columns, rows)
        )

    def widest_texts(
        self,
        columns: tuple[str, ...],
        rows: tuple[tuple[object, ...], ...],
    ) -> tuple[str, ...]:
        """Return each column's longest rendered text, header and row sample."""
        cells = self.cell_texts(len(columns), rows)
        return tuple(
            max((header, *texts), key=len)
            for header, texts in zip(columns, cells, strict=True)
        )

    def cell_texts(
        self, count: int, rows: tuple[tuple[object, ...], ...]
    ) -> tuple[tuple[str, ...], ...]:
        """Return each column's rendered cells from the first 200 rows."""
        sample = rows[:_SAMPLE_ROWS]
        return tuple(
            tuple(str(row[column]) for row in sample if column < len(row))
            for column in range(count)
        )

    @staticmethod
    def _clamp(width: int) -> float:
        """Clamp a character width to the stretch-weight range."""
        return min(max(float(width), _MIN_WEIGHT), _MAX_WEIGHT)
