"""SavedSort — the sort a table had when it was last seen, or that none was saved."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from collections.abc import Sequence

__all__ = ["SavedSort", "SortSpecs"]

# ImGui's own view of a sort: ``(column_index, ascending)``, in priority order.
type SortSpecs = tuple[tuple[int, bool], ...]
# What is kept: the column's label, which survives columns being added, removed or
# reordered, where an index would land on whichever column took its place.
type LabelledSort = tuple[tuple[str, bool], ...]


@final
class SavedSort:
    """A table's saved sort by column label, or the lack of one.

    Never saved and saved as unsorted are different facts, so absence is not an
    empty tuple.
    """

    # None = nothing saved; () = saved as unsorted.
    _specs: LabelledSort | None
    __slots__ = ("_specs",)

    def __new__(cls, specs: LabelledSort | None = None) -> Self:
        self = super().__new__(cls)
        self._specs = specs
        return self

    @classmethod
    def from_live(cls, live: SortSpecs, columns: Sequence[str]) -> Self:
        """Save ``live`` (ImGui's index-based sort) against ``columns``' labels."""
        return cls(tuple((columns[index], ascending) for index, ascending in live))

    @property
    def is_saved(self) -> bool:
        """Report whether a sort, possibly an empty one, was saved."""
        return self._specs is not None

    def within(self, columns: Sequence[str]) -> SortSpecs:
        """Return the saved sort as indices into ``columns``.

        A column whose label is no longer there takes its sort with it. Empty
        means nothing to restore, whether none was saved or it was saved as
        unsorted: ImGui cannot clear a sort, so the reset's default stays.
        """
        return tuple(
            (columns.index(label), ascending)
            for label, ascending in self._specs or ()
            if label in columns
        )
