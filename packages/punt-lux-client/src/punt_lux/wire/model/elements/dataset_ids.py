"""``DatasetIds`` — the ids of the wider dataset a filtered table shows a part of.

A cell style may name any row of the dataset, so it outlives the filter that hides
its row. The ids are the dataset's, not the shown rows': an outside refresh of the
rows replaces the dataset and so clears them, while the dataset's owner (the filter
model) declares them for the patch it makes of the shown rows.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from collections.abc import Generator

__all__ = ["DatasetIds"]


class DatasetIds:
    """Hold the dataset's row ids and whether a patch in force is its owner's."""

    _ids: frozenset[str]
    _is_owned: bool

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._ids = frozenset()
        self._is_owned = False
        return self

    @property
    def ids(self) -> frozenset[str]:
        """Return the ids of every row of the dataset, shown or hidden."""
        return self._ids

    def record(self, row_ids: frozenset[str]) -> None:
        """Record the ids of the dataset."""
        self._ids = row_ids

    @contextmanager
    def owning(self, row_ids: frozenset[str]) -> Generator[None]:
        """Declare ``row_ids`` and keep them through the owner's own rows patch.

        A patch that is refused leaves the ids declared before it, so a rolled-back
        patch does not keep the new ids beside the old rows.
        """
        before = self._ids
        self.record(row_ids)
        self._is_owned = True
        try:
            yield
        except BaseException:
            self._ids = before
            raise
        finally:
            self._is_owned = False

    def refreshed(self) -> None:
        """Clear the ids when the rows are replaced from outside the dataset's owner."""
        if not self._is_owned:
            self._ids = frozenset()
