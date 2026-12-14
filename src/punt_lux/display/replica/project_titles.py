"""ProjectTitles: the titles the Projects submenus show, across every Hub.

Each Hub numbers its own submenus, but one bar shows every Hub's, so the Display
numbers them again where they meet (DES-103 decision 4). It does so once, when a
Hub's menu arrives, and keeps the result: painting the bar only looks titles up.

A submenu keeps its title for as long as its Hub keeps sending it. Every title is
reserved exactly as it was sent before any duplicate is numbered, so a number
never lands on a title another Hub sent. When a submenu leaves, nobody is
renamed except that the senior holder numbered against the title it freed takes
that title (DES-064). Titles are numbered within one machine, and only
afterwards, once the submenus name more than one machine, led with it,
``mac :: lux``; a machine joining or leaving therefore changes no number. A last
pass numbers any two titles that would still read the same on the bar, such as
a project with a host beside one with none.
"""

from __future__ import annotations

import logging
from collections import Counter
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.menus.wire import WireMenu
from punt_lux.display.replica.settled_titles import SettledTitles, TitleKey
from punt_lux.wire.model.host_menu_names import HostMenuNames
from punt_lux.wire.model.menu_name import MenuNames

if TYPE_CHECKING:
    from collections.abc import Iterable

    from punt_lux.wire.model.identity import HubId

logger = logging.getLogger(__name__)

__all__ = ["ProjectTitles"]


@final
class ProjectTitles:
    """The numbered title each Hub's Projects submenu holds, kept between menus."""

    _names: HostMenuNames[TitleKey]
    _visible: MenuNames[TitleKey]
    _settled: SettledTitles
    _warned: set[HubId]
    __slots__ = ("_names", "_settled", "_visible", "_warned")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._names = HostMenuNames()
        self._visible = MenuNames()
        self._settled = SettledTitles({})
        self._warned = set()
        return self

    def refresh(self, menus: Iterable[tuple[HubId, WireMenu]]) -> None:
        """Renumber every Hub's submenus, keeping each title already held."""
        nested = self._nested(menus)
        numbered = self._names.sync(
            {(hub, sub.label, sub.host): (sub.host, sub.label) for hub, sub in nested}
        )
        named = len({host for _, _, host in numbered} - {""}) > 1
        led = self._led(numbered, named=named)
        self._settled = SettledTitles(self._visible.sync(led))

    @staticmethod
    def _nested(
        menus: Iterable[tuple[HubId, WireMenu]],
    ) -> list[tuple[HubId, WireMenu]]:
        """Return every submenu directly under each Hub's top-level menus."""
        return [
            (hub, sub)
            for hub, top in menus
            for sub in top.entries
            if isinstance(sub, WireMenu)
        ]

    @staticmethod
    def _led(numbered: dict[TitleKey, str], *, named: bool) -> dict[TitleKey, str]:
        """Return the titles, each led by its machine when several are named."""
        return {
            key: f"{key[2]} :: {title}" if named and key[2] else title
            for key, title in numbered.items()
        }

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
