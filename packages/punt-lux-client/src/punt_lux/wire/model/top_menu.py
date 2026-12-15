"""TopMenu: the top-level menus a Hub's clients are listed under, and which one each is.

A client with a repository is listed under ``Projects``. The terminal daemon is
listed under ``Terminals``. Every other client has no repository and is a
machine-wide service, listed under ``Services``. The Hub decides which with
:meth:`TopMenu.of`; the Display orders the bar with :meth:`TopMenu.rank`, so the
order is one fact held in one place.
"""

from __future__ import annotations

from enum import Enum
from itertools import chain
from typing import TYPE_CHECKING, Protocol

from punt_lux.wire.model.menu_models import Menu

if TYPE_CHECKING:
    from collections.abc import Iterable

    from punt_lux.wire.model.client_identity import ClientIdentity
    from punt_lux.wire.model.menu_models import MenuEntry

__all__ = ["TopMenu", "TopMenuMember"]


class TopMenuMember(Protocol):
    """One client's contribution to a top-level menu."""

    @property
    def label(self) -> str:
        """The name the client's submenu shows."""
        ...

    @property
    def top_menu(self) -> TopMenu:
        """The top-level menu the client is listed under."""
        ...

    def menu(self) -> Menu:
        """Return the contribution as a submenu named for the client."""
        ...

    def entries(self) -> list[MenuEntry]:
        """Return the contribution as bare commands."""
        ...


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
    def rank(cls, label: str) -> int:
        """Return where a menu titled *label* sits in the bar; an unknown one last."""
        order = [menu.value for menu in cls]
        return order.index(label) if label in order else len(order)

    @classmethod
    def menus_over(cls, members: Iterable[TopMenuMember]) -> list[Menu]:
        """Return each menu that has a member listed under it, in bar order.

        A menu's members come in label order, so the bar is stable across reads.
        """
        listed = sorted(members, key=lambda member: member.label)
        menus = (top.menu_of(m for m in listed if m.top_menu is top) for top in cls)
        return [menu for menu in menus if menu is not None]

    def menu_of(self, members: Iterable[TopMenuMember]) -> Menu | None:
        """Return this menu over *members*, or None when none is listed under it.

        Each member is a submenu where :attr:`nests_clients`, otherwise its
        commands sit directly under the menu.
        """
        listed = list(members)
        if not listed:
            return None
        items: list[MenuEntry] = (
            [member.menu() for member in listed]
            if self.nests_clients
            else list(chain.from_iterable(member.entries() for member in listed))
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
