"""ProjectTitles: the titles the Projects submenus show, across every Hub.

Each Hub numbers its own submenus, but one bar shows every Hub's, so the Display
numbers them again where they meet (DES-103 decision 4). It does so once, when a
Hub's menu arrives, and keeps the result: painting the bar only looks titles up.

A submenu keeps its title for as long as its Hub keeps sending it. Every title is
reserved exactly as it was sent before any duplicate is numbered, so a number
never lands on a title another Hub sent, and one submenu leaving never renames
another. Once the submenus name more than one machine, each title leads with its
machine, ``mac :: lux``.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.menus.wire import WireMenu
from punt_lux.wire.model.menu_name import MenuNames

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from punt_lux.wire.model.identity import HubId

logger = logging.getLogger(__name__)

__all__ = ["ProjectTitles"]

# A submenu as one Hub sent it: which Hub, its title, and the machine it declared.
type _Key = tuple[HubId, str, str]


@final
class ProjectTitles:
    """The numbered title each Hub's Projects submenu holds, kept between menus."""

    _names: MenuNames[_Key]
    _titles: dict[_Key, str]
    _warned: set[HubId]
    __slots__ = ("_names", "_titles", "_warned")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._names = MenuNames()
        self._titles = {}
        self._warned = set()
        return self

    def refresh(self, menus: Iterable[tuple[HubId, WireMenu]]) -> None:
        """Renumber every Hub's submenus, keeping each title already held."""
        nested = [
            (hub, sub)
            for hub, top in menus
            for sub in top.entries
            if isinstance(sub, WireMenu)
        ]
        named = len({sub.host for _, sub in nested} - {""}) > 1
        self._titles = self._names.sync(
            {
                (hub, sub.label, sub.host): self._base(sub, named=named)
                for hub, sub in nested
            }
        )

    def arrived(self, hub: HubId, menus: Iterable[WireMenu]) -> None:
        """Warn once per Hub that sends a project with no machine named."""
        hostless = any(
            isinstance(sub, WireMenu) and not sub.host
            for top in menus
            for sub in top.entries
        )
        if hostless and hub not in self._warned:
            self._warned.add(hub)
            logger.warning(
                "Hub %s sent a Projects submenu without a host; its projects"
                " cannot be told from another machine's",
                hub.wire_token,
            )

    def forget(self, hub: HubId) -> None:
        """Let go of a departed Hub's warning; its titles go at the next refresh."""
        self._warned.discard(hub)

    def of(self, hub: HubId, top: WireMenu) -> Iterator[str]:
        """Yield the title of each submenu directly under *top*, in order."""
        for sub in top.entries:
            if isinstance(sub, WireMenu):
                yield self._titles[(hub, sub.label, sub.host)]

    @staticmethod
    def _base(sub: WireMenu, *, named: bool) -> str:
        """Return *sub*'s title before numbering, led by its machine if named."""
        return f"{sub.host} :: {sub.label}" if named and sub.host else sub.label
