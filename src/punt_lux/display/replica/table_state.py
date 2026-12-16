"""TableState — what the Display remembers about one table between frames."""

from __future__ import annotations

from typing import Self, final

from punt_lux.display.replica.applied_widths import AppliedWidths
from punt_lux.display.replica.saved_sort import SavedSort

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

    def forget(self) -> None:
        """Drop everything recorded: ImGui holds a new table under this id."""
        self._widths = AppliedWidths()
        self._is_reset_pending = False
        self._sort = SavedSort()

    def arm_reset(self) -> None:
        """Note that a width reset has been requested of ImGui."""
        self._is_reset_pending = True

    def reset_ran(self) -> None:
        """Note that the armed reset has taken effect."""
        self._is_reset_pending = False

    def save_sort(self, sort: SavedSort) -> None:
        """Save the viewer's sort so a reset can restore it."""
        self._sort = sort


@final
class TableStates:
    """The Display's table records, keyed by the id ImGui holds each table under.

    A record lives as long as ImGui keeps its table, which outlasts a scene's
    widget state, so a table shown again finds the widths and sort it was left
    with. Two tables that share an element id in different windows are told apart
    by ImGui's id, which includes the window.
    """

    _tables: dict[int, TableState]
    __slots__ = ("_tables",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._tables = {}
        return self

    def state_for(self, table_key: int) -> TableState:
        """Return the record for the table ImGui knows as ``table_key``."""
        return self._tables.setdefault(table_key, TableState())
