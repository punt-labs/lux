"""ProjectLabels: the titles of the Projects submenus (DES-103).

A title is the project's name, numbered against another project of the same
name on the same machine: ``lux``, ``lux (2)``. Which machine a submenu is on is
the submenu's own host field, not part of its title; the Display names the
machine once more than one is connected. Session names are not used here, so a
checkout is ``lux`` however many sessions work in it.
"""

from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING, Self, final

from punt_lux.wire.model.menu_name import MenuNames

if TYPE_CHECKING:
    from punt_lux.hub.named_sessions import NamedGroup

__all__ = ["ProjectLabels"]


@final
class ProjectLabels:
    """Title each project submenu of one read of the live groups."""

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    @staticmethod
    def of(groups: list[NamedGroup]) -> list[str]:
        """Return one title per group, numbered within its machine."""
        by_host: defaultdict[str, MenuNames[int]] = defaultdict(MenuNames)
        for index, group in enumerate(groups):
            by_host[group.host].take(index, group.project)
        return [by_host[group.host].labels()[i] for i, group in enumerate(groups)]
