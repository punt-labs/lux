"""ArrivalWarnings: what a Hub's Projects menu leaves unnameable, said on arrival."""

from __future__ import annotations

import logging
from collections import Counter
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.menus.wire import WireMenu

if TYPE_CHECKING:
    from collections.abc import Iterable

    from punt_lux.wire.model.identity import HubId

logger = logging.getLogger(__name__)

__all__ = ["ArrivalWarnings"]


@final
class ArrivalWarnings:
    """Warns about a Hub's submenus that name no machine or share one title."""

    _warned: set[HubId]
    __slots__ = ("_warned",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._warned = set()
        return self

    def arrived(self, hub: HubId, menus: Iterable[WireMenu]) -> None:
        """Warn about what a Hub's arrival leaves unnameable: no machine, same title.

        A Hub that sends a project with no machine is warned about once. Two
        submenus with one title and machine, and no declared project, read as one
        project, so they share a title; that is warned about on every arrival
        that has it, never per frame.
        """
        subs = self._projects_under(menus)
        if hub not in self._warned and not all(sub.host for sub in subs):
            self._warned.add(hub)
            logger.warning(
                "Hub %r sent a submenu without a host; its entries"
                " cannot be told from another machine's",
                hub,
            )
        self._warn_shared(hub, subs)

    @staticmethod
    def _projects_under(menus: Iterable[WireMenu]) -> list[WireMenu]:
        """Return the submenus that name a project or a service.

        A host is titled by its machine, so it is not one itself; the daemons
        inside it are.
        """
        found: list[WireMenu] = []
        for top in menus:
            for sub in ArrivalWarnings._submenus(top):
                found.extend(ArrivalWarnings._submenus(sub) if sub.is_host else [sub])
        return found

    @staticmethod
    def _submenus(menu: WireMenu) -> list[WireMenu]:
        """Return the menus directly under *menu*, leaving out its commands."""
        return [e for e in menu.entries if isinstance(e, WireMenu)]

    @staticmethod
    def _warn_shared(hub: HubId, subs: list[WireMenu]) -> None:
        """Warn of each title and machine *hub* sent for more than one project."""
        titled = Counter((sub.label, sub.host) for sub in subs)
        distinct = {(sub.label, sub.host, sub.project(hub)) for sub in subs}
        projects = Counter((label, host) for label, host, _ in distinct)
        for (label, host), shared in sorted(titled.items()):
            if shared > projects[(label, host)]:
                logger.warning(
                    "Hub %r sent %d submenus titled %r on host %r;"
                    " they share one title",
                    hub,
                    shared,
                    label,
                    host,
                )

    def forget(self, hub: HubId) -> None:
        """Let go of a departed Hub's warning."""
        self._warned.discard(hub)
