"""SortMemory — what a table remembers of its sort, saved or not."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from collections.abc import Sequence

    from punt_lux.display.replica.saved_sort import SortSpecs

__all__ = ["SortMemory"]


@runtime_checkable
class SortMemory(Protocol):
    """A remembered sort, or the stand-in for one that never existed."""

    def within(self, columns: Sequence[str], /) -> SortSpecs:
        """Return the remembered sort as indices into ``columns``."""
        ...
