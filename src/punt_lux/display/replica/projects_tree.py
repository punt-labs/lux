"""ProjectsTree: the callback menus of every Hub, composed once into one tree.

The tree holds ``Projects``, ``Terminals`` and ``Services``, whichever of them a
Hub sent. The bar draws this tree and ``list_menus`` reports it, so the two cannot
differ. It is rebuilt when a Hub's menus arrive or a Hub is forgotten, never while
painting. Each line in it carries the Hub its click routes to.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.menus.held_item_labels import HeldItemLabels
from punt_lux.display.menus.menu_merge import MenuMerge
from punt_lux.display.menus.wire import WireMenu
from punt_lux.display.replica.arrival_warnings import ArrivalWarnings
from punt_lux.display.replica.machine_lead import MachineLead
from punt_lux.display.replica.menu_by_hub import MenuByHub
from punt_lux.display.replica.project_bases import ProjectBases
from punt_lux.display.replica.project_titles import ProjectTitles
from punt_lux.wire.model.identity import HubId, HubScopedKey, HubScopedStore
from punt_lux.wire.model.top_menu import TopMenu

if TYPE_CHECKING:
    from collections.abc import Sequence

    from punt_lux.display.menus.project_ref import ProjectGroup

_LOCAL = "callback_menus"

__all__ = ["ProjectsTree"]


@final
class ProjectsTree:
    """Every Hub's callback menus as one tree, each project under one title."""

    _sent: HubScopedStore[tuple[WireMenu, ...]]
    _titles: ProjectTitles
    _bases: ProjectBases
    _warnings: ArrivalWarnings
    _items: HeldItemLabels
    _menus: tuple[WireMenu, ...]
    __slots__ = ("_bases", "_items", "_menus", "_sent", "_titles", "_warnings")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._sent = HubScopedStore()
        self._titles = ProjectTitles()
        self._bases = ProjectBases()
        self._warnings = ArrivalWarnings()
        self._items = HeldItemLabels()
        self._menus = ()
        return self

    @property
    def menus(self) -> tuple[WireMenu, ...]:
        """Return the composed top-level menus, the same tuple until a rebuild."""
        return self._menus

    @property
    def hubs(self) -> frozenset[HubId]:
        """Return the Hubs whose menus are listed."""
        return frozenset(self._sent.hubs())

    def replace(self, payloads: Sequence[object], hub: HubId) -> None:
        """Take one Hub's callback menus and compose every Hub's again."""
        menus = WireMenu.accepted(
            payloads, origin=_LOCAL, hub=hub, bar="callback menu", kind="callback menus"
        )
        self._sent.put(HubScopedKey(hub, _LOCAL), menus)
        self._warnings.arrived(hub, menus)
        self._rebuild()

    def forget(self, hub: HubId) -> None:
        """Drop a departed Hub's menus and what was kept for it, then compose again."""
        self._sent.drop_hub(hub)
        self._warnings.forget(hub)
        self._bases.forget(hub)
        self._rebuild()

    def _rebuild(self) -> None:
        """Compose every Hub's menus again, keeping each held title and number."""
        sent = list(MenuByHub.pairs(self._sent))
        lead = MachineLead(sent)
        nested = [(hub, sub) for hub, top in sent for sub in self._submenus(top)]
        titles = self._titles.refresh(
            self._bases.declared(nested), self._bases.ordinals(nested)
        )
        tops = [lead.applied(hub, self._owned(hub, top, titles)) for hub, top in sent]
        items = HeldItemLabels(self._items.kept)
        joined = MenuMerge.by_project(items).joined_by_label(tops)
        # Hubs each send their menus in bar order, but one Hub may send only
        # Services where another sends Projects.
        self._menus = tuple(sorted(joined, key=lambda menu: TopMenu.rank(menu.label)))
        self._items = items

    @staticmethod
    def _submenus(top: WireMenu) -> list[WireMenu]:
        """Return the submenus directly under *top*."""
        return [entry for entry in top.entries if isinstance(entry, WireMenu)]

    @staticmethod
    def _owned(hub: HubId, top: WireMenu, titles: dict[ProjectGroup, str]) -> WireMenu:
        """Return *top* with each submenu under its project's title, routed to *hub*."""
        return top.titled(lambda sub: titles[sub.project(hub)]).owned_by(hub)
