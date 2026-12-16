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
type _LabelledSort = tuple[tuple[_Column, bool], ...]


@final
class SavedSort:
    """A table's saved sort, keyed by column label rather than by index.

    The label survives columns being added, removed or reordered, where an index
    would land on whichever column took its place. A sort saved as unsorted is an
    empty ``SavedSort``; a table that never had a sort holds ``NoSavedSort``.
    """

    _specs: _LabelledSort
    __slots__ = ("_specs",)

    def __new__(cls, specs: _LabelledSort) -> Self:
        self = super().__new__(cls)
        self._specs = specs
        return self

    @classmethod
    def from_live(cls, live: SortSpecs, columns: Sequence[str]) -> Self:
        """Save ``live`` (ImGui's index-based sort) against ``columns``' labels."""
        keys = cls._keys(columns)
        return cls(tuple((keys[index], ascending) for index, ascending in live))

    def within(self, columns: Sequence[str]) -> SortSpecs:
        """Return the saved sort as indices into ``columns``.

        A column that is no longer there takes its sort with it. Empty means
        nothing to restore: ImGui cannot clear a sort, so the reset's default
        stays.
        """
        index_of = {key: index for index, key in enumerate(self._keys(columns))}
        return tuple(
            (index_of[key], ascending)
            for key, ascending in self._specs
            if key in index_of
        )

    @staticmethod
    def _keys(columns: Sequence[str]) -> tuple[_Column, ...]:
        seen: Counter[str] = Counter()
        keys: list[_Column] = []
        for label in columns:
            keys.append((label, seen[label]))
            seen[label] += 1
        return tuple(keys)
