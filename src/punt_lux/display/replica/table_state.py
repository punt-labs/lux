"""TableState — what the Display remembers about one table between frames."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Self, final

__all__ = ["SortSpecs", "TableState", "TableStates"]

type SortSpecs = tuple[tuple[int, bool], ...]


@dataclass(slots=True)
class TableState:
    """One table's applied widths, its pending reset, and the sort to carry over.

    ImGui drops a table's sort order when its columns re-initialise, so the sort
    is recorded every frame and put back once the reset has run.
    """

    # None = no widths recorded yet (a fresh table, or its state was dropped);
    # () is a recorded "no explicit widths".
    widths: tuple[float, ...] | None = None
    is_reset_pending: bool = False
    sort: SortSpecs = field(default_factory=tuple)


@final
class TableStates:
    """The Display's table records, keyed by element id apart from widget values."""

    _tables: dict[str, TableState]
    __slots__ = ("_tables",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._tables = {}
        return self

    def state_for(self, element_id: str) -> TableState:
        """Return the record for table ``element_id``, creating it on first use."""
        return self._tables.setdefault(element_id, TableState())

    def discard(self, element_id: str) -> None:
        """Drop the record for ``element_id``; no-op if absent."""
        self._tables.pop(element_id, None)

    def clear(self) -> None:
        """Drop every record."""
        self._tables.clear()
