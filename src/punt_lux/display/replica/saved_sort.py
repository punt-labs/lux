"""SavedSort — the sort a table had when it was last seen, kept by column label."""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from collections.abc import Sequence

__all__ = ["SavedSort", "SortSpecs"]

# ImGui's own view of a sort: ``(column_index, ascending)``, in priority order.
type SortSpecs = tuple[tuple[int, bool], ...]
# A column named by its label and which occurrence of that label it is, so two
# columns that share a label stay distinct.
type _Column = tuple[str, int]
# Each sorted column: its key, the index it had, and whether it was ascending.
type _LabelledSort = tuple[tuple[_Column, int, bool], ...]


@final
class SavedSort:
    """A table's saved sort, keyed by column label rather than by index.

    The label survives columns being added, removed or reordered, where an index
    would land on whichever column took its place. A sort saved as unsorted is an
    empty ``SavedSort``; a table that never had a sort holds ``NoSavedSort``.
    """

    _specs: _LabelledSort
    # Every column of the table when the sort was saved, sorted or not.
    _columns: tuple[_Column, ...]
    __slots__ = ("_columns", "_specs")

    def __new__(cls, specs: _LabelledSort, columns: tuple[_Column, ...]) -> Self:
        self = super().__new__(cls)
        self._specs = specs
        self._columns = columns
        return self

    @classmethod
    def from_live(cls, live: SortSpecs, columns: Sequence[str]) -> Self:
        """Save ``live`` (ImGui's index-based sort) against ``columns``' labels."""
        keys = cls._keys(columns)
        return cls(
            tuple((keys[index], index, ascending) for index, ascending in live),
            keys,
        )

    def within(self, columns: Sequence[str]) -> SortSpecs:
        """Return the saved sort as indices into ``columns``.

        A column follows its label to wherever it now is. A column whose label is
        gone was renamed when the column count is unchanged and the column now at
        its old index has a label that was not there before: its sort stays on
        that index. Otherwise it was removed, or its place was taken by a column
        that already existed, and its sort is dropped. Empty means nothing to
        restore: ImGui cannot clear a sort, so the declared default stays.
        """
        where = self._placements(columns)
        return tuple(
            (where[key], ascending)
            for key, _saved_index, ascending in self._specs
            if key in where
        )

    def _placements(self, columns: Sequence[str]) -> dict[_Column, int]:
        """Map each saved column to where it now is, by label, else by position."""
        keys = self._keys(columns)
        by_label = {key: index for index, key in enumerate(keys)}
        if len(keys) != len(self._columns):
            return by_label
        return self._renamed(keys) | by_label

    def _renamed(self, keys: tuple[_Column, ...]) -> dict[_Column, int]:
        """Map the sorted columns to their old index where a new label took it."""
        return {
            key: index
            for key, index, _ in self._specs
            if keys[index] not in self._columns
        }

    @staticmethod
    def _keys(columns: Sequence[str]) -> tuple[_Column, ...]:
        seen: Counter[str] = Counter()
        keys: list[_Column] = []
        for label in columns:
            keys.append((label, seen[label]))
            seen[label] += 1
        return tuple(keys)
