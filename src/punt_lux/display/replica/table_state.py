"""TableState — what the Display remembers about one table between frames."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.replica.declared_columns import DeclaredColumns
from punt_lux.display.replica.measured_fit_width import MeasuredFitWidth
from punt_lux.display.replica.no_saved_sort import NoSavedSort
from punt_lux.display.replica.saved_sort import SavedSort

if TYPE_CHECKING:
    from collections.abc import Sequence

    from punt_lux.display.replica.saved_sort import SortSpecs
    from punt_lux.display.replica.sort_memory import SortMemory

__all__ = ["TableState"]


@final
class TableState:
    """One table's applied widths and labels, its pending reset, and its sort.

    ImGui drops a table's sort order when its columns re-initialise, so the sort
    is saved every frame and put back once the reset has run. ImGui keeps a sort
    by column index, so a change of column labels is reset the same way.
    """

    _declared: DeclaredColumns
    _is_reset_pending: bool
    _sort: SortMemory
    _fit: MeasuredFitWidth
    __slots__ = ("_declared", "_fit", "_is_reset_pending", "_sort")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._declared = DeclaredColumns()
        self._is_reset_pending = False
        self._sort = NoSavedSort()
        self._fit = MeasuredFitWidth()
        return self

    @property
    def fit(self) -> MeasuredFitWidth:
        """Return the width ImGui measured this table's columns to need."""
        return self._fit

    @property
    def is_reset_pending(self) -> bool:
        """Report whether a width reset is armed and has not yet been restored."""
        return self._is_reset_pending

    def note_declared(self, widths: tuple[float, ...], columns: Sequence[str]) -> bool:
        """Record the declared widths and labels; return whether either changed."""
        return self._declared.record(widths, tuple(columns))

    def save_sort(self, live: SortSpecs, columns: Sequence[str]) -> None:
        """Save ImGui's index-based sort against the labels of ``columns``."""
        self._sort = SavedSort.from_live(live, columns)

    def sort_within(self, columns: Sequence[str]) -> SortSpecs:
        """Return the saved sort as indices into ``columns``."""
        return self._sort.within(columns)

    def forget(self) -> None:
        """Drop everything recorded: ImGui holds a new table under this id."""
        self._declared = DeclaredColumns()
        self._is_reset_pending = False
        self._sort = NoSavedSort()
        self._fit = MeasuredFitWidth()

    def arm_reset(self) -> None:
        """Note that a width reset has been requested of ImGui."""
        self._is_reset_pending = True

    def reset_ran(self) -> None:
        """Note that the armed reset has taken effect."""
        self._is_reset_pending = False
