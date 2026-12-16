"""NoSavedSort — the sort memory of a table that has never been sorted."""

from __future__ import annotations

from typing import TYPE_CHECKING, final

if TYPE_CHECKING:
    from collections.abc import Sequence

    from punt_lux.display.replica.saved_sort import SortSpecs

__all__ = ["NoSavedSort"]


@final
class NoSavedSort:
    """Stand in for a saved sort that does not exist: nothing to restore."""

    __slots__ = ()

    def within(self, _columns: Sequence[str]) -> SortSpecs:
        """Return nothing: there is no sort to restore."""
        return ()
