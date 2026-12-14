"""ProjectLabels: the titles of the Projects submenus (DES-103 decision 4).

One machine needs no host in a title. Once a second machine is connected, every
submenu says which machine it is on, ``okinos :: lux``, and a number then tells
apart only the checkouts that share a directory name on one machine.
"""

from __future__ import annotations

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
        """Return one title per group: its roster name, or ``host :: project``."""
        if len({group.host for group in groups}) <= 1:
            return [group.name for group in groups]
        names = MenuNames[int]()
        for index, group in enumerate(groups):
            names.take(index, f"{group.host} :: {group.project}")
        held = names.labels()
        return [held[index] for index in range(len(groups))]
