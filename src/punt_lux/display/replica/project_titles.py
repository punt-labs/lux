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
from collections import Counter
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.menus.wire import WireMenu
from punt_lux.display.replica.settled_titles import SettledTitles, TitleKey
from punt_lux.wire.model.menu_name import MenuNames

if TYPE_CHECKING:
    from collections.abc import Iterable

    from punt_lux.wire.model.identity import HubId

logger = logging.getLogger(__name__)

__all__ = ["ProjectTitles"]


@final
class ProjectTitles:
    """The numbered title each Hub's Projects submenu holds, kept between menus."""

    _names: MenuNames[TitleKey]
    _settled: SettledTitles
    _warned: set[HubId]
    __slots__ = ("_names", "_settled", "_warned")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._names = MenuNames()
        self._settled = SettledTitles({})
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
        self._settled = SettledTitles(
            self._names.sync(
                {
                    (hub, sub.label, sub.host): self._base(sub, named=named)
                    for hub, sub in nested
                }
            )
        )

    def arrived(self, hub: HubId, menus: Iterable[WireMenu]) -> None:
        """Warn about what a Hub's arrival leaves unnameable: no machine, same title.

        A Hub that sends a project with no machine is warned about once. Two
        submenus with one title and machine share a key, so they share a title;
        that is warned about on every arrival that has it, never per frame.
        """
        subs = [s for top in menus for s in top.entries if isinstance(s, WireMenu)]
        if hub not in self._warned and self._hostless(subs):
            self._warned.add(hub)
            logger.warning(
                "Hub %r sent a Projects submenu without a host; its projects"
                " cannot be told from another machine's",
                hub,
            )
        self._warn_shared(hub, subs)

    @staticmethod
    def _hostless(subs: list[WireMenu]) -> bool:
        """Say whether any of *subs* names no machine."""
        return not all(sub.host for sub in subs)

    @staticmethod
    def _warn_shared(hub: HubId, subs: list[WireMenu]) -> None:
        """Warn of each title and machine *hub* sent for more than one submenu."""
        keys = Counter((sub.label, sub.host) for sub in subs)
        for (label, host), count in sorted(keys.items()):
            if count > 1:
                logger.warning(
                    "Hub %r sent %d Projects submenus titled %r on host %r;"
                    " they share one title",
                    hub,
                    count,
                    label,
                    host,
                )

    def forget(self, hub: HubId) -> None:
        """Let go of a departed Hub's warning; its titles go at the next refresh."""
        self._warned.discard(hub)

    @property
    def settled(self) -> SettledTitles:
        """The titles as of the latest arrival, unaffected by any later one."""
        return self._settled

    @staticmethod
    def _base(sub: WireMenu, *, named: bool) -> str:
        """Return *sub*'s title before numbering, led by its machine if named."""
        return f"{sub.host} :: {sub.label}" if named and sub.host else sub.label
