"""SavedSort — the sort a table had when it was last seen, or that none was saved."""

from __future__ import annotations

from typing import Self, final

__all__ = ["SavedSort", "SortSpecs"]

type SortSpecs = tuple[tuple[int, bool], ...]


@final
class SavedSort:
    """A table's saved ``(column_index, ascending)`` sort, or the lack of one.

    Never saved and saved as unsorted are different facts, so absence is not an
    empty tuple.
    """

    # None = nothing saved; () = saved as unsorted.
    _specs: SortSpecs | None
    __slots__ = ("_specs",)

    def __new__(cls, specs: SortSpecs | None = None) -> Self:
        self = super().__new__(cls)
        self._specs = specs
        return self

    @property
    def is_saved(self) -> bool:
        """Report whether a sort, possibly an empty one, was saved."""
        return self._specs is not None

    def within(self, columns: int) -> SortSpecs:
        """Return the saved sort for a table of ``columns`` columns.

        A column the table no longer has would index past ImGui's column array, so
        it is dropped. Empty means nothing to restore, whether none was saved or
        it was saved as unsorted: ImGui cannot clear a sort, so the reset's default
        stays.
        """
        return tuple(spec for spec in self._specs or () if spec[0] < columns)
