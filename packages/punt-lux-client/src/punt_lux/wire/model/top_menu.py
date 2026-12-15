"""TopMenu: the top-level menus a Hub's clients are listed under, and which one each is.

A client with a repository is listed under ``Projects``. The terminal daemon is
listed under ``Terminals``. Every other client has no repository and is a
machine-wide service, listed under ``Services``. The Hub decides which with
:meth:`TopMenu.of`; the Display orders the bar with :meth:`TopMenu.rank`, so the
order is one fact held in one place.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from itertools import chain
from typing import TYPE_CHECKING

from punt_lux.wire.model.menu_models import Menu

if TYPE_CHECKING:
    from collections.abc import Iterable

    from punt_lux.wire.model.client_identity import ClientIdentity
    from punt_lux.wire.model.menu_models import MenuEntry

__all__ = ["TopMenu", "TopMenuListing"]


@dataclass(frozen=True, slots=True)
class TopMenuListing:
    """One client's submenu and the top-level menu it is listed under."""

    top: TopMenu
    submenu: Menu

    @property
    def label(self) -> str:
        """The name the submenu shows."""
        return self.submenu.label


class TopMenu(Enum):
    """A top-level menu of the callback tree, declared in bar order."""

    PROJECTS = "Projects"
    TERMINALS = "Terminals"
    SERVICES = "Services"

    @classmethod
    def of(cls, identity: ClientIdentity) -> TopMenu:
        """Return the menu a client declaring *identity* is listed under."""
        if identity.is_terminal_daemon:
            return cls.TERMINALS
        if identity.checkout is not None:
            return cls.PROJECTS
        return cls.SERVICES

    @classmethod
    def of_label(cls, label: str) -> TopMenu:
        """Return the menu titled *label*; an unknown title nests like Projects."""
        return next((menu for menu in cls if menu.label == label), cls.PROJECTS)

    @classmethod
    def rank(cls, label: str) -> int:
        """Return where a menu titled *label* sits in the bar; an unknown one last."""
        order = [menu.value for menu in cls]
        return order.index(label) if label in order else len(order)

    @classmethod
    def menus_over(cls, listings: Iterable[TopMenuListing]) -> list[Menu]:
        """Return each menu that has a submenu listed under it, in bar order.

        A menu's submenus come in label order, so the bar is stable across reads.
        """
        ordered = sorted(listings, key=lambda listing: listing.label)
        menus = (top.menu_of(x for x in ordered if x.top is top) for top in cls)
        return [menu for menu in menus if menu is not None]

    def menu_of(self, listings: Iterable[TopMenuListing]) -> Menu | None:
        """Return this menu over *listings*, or None when none is listed under it.

        Each is a submenu where :attr:`nests_clients`, otherwise its commands sit
        directly under the menu.
        """
        listed = [listing.submenu for listing in listings]
        if not listed:
            return None
        items: list[MenuEntry] = (
            list(listed)
            if self.nests_clients
            else list(chain.from_iterable(submenu.items for submenu in listed))
        )
        return Menu(label=self.label, items=items)

    @property
    def label(self) -> str:
        """The title this menu shows."""
        return self.value

    @property
    def nests_clients(self) -> bool:
        """Whether each client is a submenu here, or its commands sit directly under it.

        The terminal daemon is the only client under ``Terminals`` and has one
        command, so a submenu named for it would hold a single line.
        """
        return self is not TopMenu.TERMINALS
