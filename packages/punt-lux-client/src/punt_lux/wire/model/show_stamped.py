"""ShowStamped — an element the Hub numbers each time it enters a scene."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

__all__ = ["ShowStamped"]


@runtime_checkable
class ShowStamped(Protocol):
    """An element whose close names the showing it closes.

    The Hub stamps a fresh number on every install, so a close that outlived
    its showing (the same id shown again meanwhile) is told from the current one.
    """

    def stamp_show(self, generation: int) -> None:
        """Record the number of this showing."""
        ...
