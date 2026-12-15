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
``mac :: lux``. A last pass numbers any two titles that would still read the
same on the bar, such as a project with a host beside one with none; the oldest
project keeps the plain text, so a machine joining or leaving changes no number.
"""

from __future__ import annotations

import logging
from collections import Counter
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.menus.wire import WireMenu
from punt_lux.display.replica.settled_titles import SettledTitles
from punt_lux.display.replica.title_seniority import TitleSeniority
from punt_lux.wire.model.host_menu_names import HostMenuNames

if TYPE_CHECKING:
    from collections.abc import Iterable

    from punt_lux.display.menus.project_ref import ProjectGroup
    from punt_lux.wire.model.identity import HubId

logger = logging.getLogger(__name__)

__all__ = ["ProjectTitles"]


@final
class ProjectTitles:
    """The numbered title each Hub's Projects submenu holds, kept between menus."""

    _names: HostMenuNames[ProjectGroup]
    _seniority: TitleSeniority
    _settled: SettledTitles
    _warned: set[HubId]
    __slots__ = ("_names", "_seniority", "_settled", "_warned")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._names = HostMenuNames()
        self._seniority = TitleSeniority()
        self._settled = SettledTitles({})
        self._warned = set()
        return self

    def refresh(self, menus: Iterable[tuple[HubId, WireMenu]]) -> None:
        """Renumber every project, keeping each title already held.

        Projects are numbered on the name before any number, so a title a Hub
        already numbered is never numbered again; the submenus of one project
        share its title wherever they came from.
        """
        nested = self._nested(menus)
        numbered = self._names.sync(
            {sub.project(hub): (sub.host, sub.base) for hub, sub in nested}
        )
        named = len({host for _, host, _ in numbered} - {""}) > 1
        self._seniority.listed(numbered)
        visible = self._seniority.distinct(self._led(numbered, named=named))
        self._settled = SettledTitles(
            {
                (hub, sub.label, sub.host): visible[sub.project(hub)]
                for hub, sub in nested
            }
        )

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
    def _led(
        numbered: dict[ProjectGroup, str], *, named: bool
    ) -> dict[ProjectGroup, str]:
        """Return the titles, each led by its machine when several are named."""
        return {
            key: f"{key[1]} :: {title}" if named and key[1] else title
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
        for (label, host), shared in sorted(keys.items()):
            if shared > 1:
                logger.warning(
                    "Hub %r sent %d Projects submenus titled %r on host %r;"
                    " they share one title",
                    hub,
                    shared,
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
