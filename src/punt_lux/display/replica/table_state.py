"""TableState — what the Display remembers about one table between frames."""

from __future__ import annotations

from typing import Self, final

from punt_lux.display.replica.applied_widths import AppliedWidths
from punt_lux.display.replica.saved_sort import SavedSort, SortSpecs

__all__ = ["TableState", "TableStates"]


@final
class TableState:
    """One table's applied widths, its pending reset, and the sort to carry over.

    ImGui drops a table's sort order when its columns re-initialise, so the sort
    is saved every frame and put back once the reset has run.
    """

    _widths: AppliedWidths
    _is_reset_pending: bool
    _sort: SavedSort
    __slots__ = ("_is_reset_pending", "_sort", "_widths")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._widths = AppliedWidths()
        self._is_reset_pending = False
        self._sort = SavedSort()
        return self

    @property
    def is_reset_pending(self) -> bool:
        """Report whether a width reset is armed and has not yet been restored."""
        return self._is_reset_pending

    @property
    def saved_sort(self) -> SavedSort:
        """Return the sort to carry across a reset."""
        return self._sort

    def record_widths(self, widths: tuple[float, ...]) -> bool:
        """Record the applied widths; return whether they changed."""
        return self._widths.record(widths)

    def arm_reset(self) -> None:
        """Note that a width reset has been requested of ImGui."""
        self._is_reset_pending = True

    def reset_ran(self) -> None:
        """Note that the armed reset has taken effect."""
        self._is_reset_pending = False

    def save_sort(self, specs: SortSpecs) -> None:
        """Save the viewer's sort so a reset can restore it."""
        self._sort = SavedSort(specs)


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
