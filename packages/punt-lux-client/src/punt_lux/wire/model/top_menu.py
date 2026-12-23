"""TopMenu: the top-level menus a Hub's clients are listed under, and which one each is.

A client with a repository is listed under ``Projects``. Every other client has no
repository and is a machine-wide service, listed under ``Services``, in a submenu
for its host and then one for itself. The Hub decides which with
:meth:`TopMenu.of`; the Display orders the bar with :meth:`TopMenu.rank`, so the
order is one fact held in one place.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING

from punt_lux.kernel.local_host import LocalHost
from punt_lux.wire.model.menu_models import Menu

if TYPE_CHECKING:
    from collections.abc import Iterable

    from punt_lux.wire.model.client_identity import ClientIdentity
    from punt_lux.wire.model.menu_models import MenuEntry

__all__ = ["TopMenu", "TopMenuListing"]

# The tag a Hub puts first on the identity of a host submenu. Every Hub on one
# machine sends the same one, which is how the Display tells they are one host.
_HOST_TAG = "host\x1f"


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
    SERVICES = "Services"

    @classmethod
    def of(cls, identity: ClientIdentity) -> TopMenu:
        """Return the menu a client declaring *identity* is listed under."""
        return cls.PROJECTS if identity.checkout is not None else cls.SERVICES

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

        Each listing is a submenu of this menu, except under ``Services``, where
        each is a submenu of its host's submenu.
        """
        listed = [listing.submenu for listing in listings]
        if not listed:
            return None
        items: list[MenuEntry] = (
            self._by_host(listed) if self is TopMenu.SERVICES else list(listed)
        )
        return Menu(label=self.label, items=items)

    @classmethod
    def host_identity(cls, host: str) -> str:
        """Return the project identity a host submenu carries on the wire."""
        return f"{_HOST_TAG}{host}"

    @classmethod
    def is_host_identity(cls, identity: str) -> bool:
        """Return whether *identity* names a host submenu."""
        return identity.startswith(_HOST_TAG)

    @property
    def label(self) -> str:
        """The title this menu shows."""
        return self.value

    @staticmethod
    def _by_host(submenus: list[Menu]) -> list[MenuEntry]:
        """Return one submenu per host, in host order, each holding its clients.

        A host submenu is present with one host connected, so a second machine
        joining adds a line and moves nothing.
        """
        hosts: dict[str, list[MenuEntry]] = {}
        for sub in submenus:
            hosts.setdefault(sub.host or LocalHost.name(), []).append(sub)
        return [
            Menu(
                label=host,
                items=clients,
                project=TopMenu.host_identity(host),
                base=host,
            )
            for host, clients in sorted(hosts.items())
        ]
