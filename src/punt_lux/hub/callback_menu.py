"""Build the Projects menu from the live Hub sessions.

The menu nests one way and one way only: ``Projects ▸ <submenu> ▸ <command>``.
One ``Projects`` menu holds one submenu per group of live clients that
registered a callback. Every session in one checkout on one host shares a
submenu (DES-103); a client with no repository, voxd, keeps a submenu named
for itself. DES-064's collision-numbering tells two different checkouts of one
directory name apart (``lux``, ``lux (2)``), and entries that read the same
within one submenu are numbered too (``Beads``, ``Beads (2)``).

The menu is the live roster made visible. A submenu exists exactly while at
least one of its members holds a lease — presence of those who registered,
not of every connection; a cli invocation's short lease passes without
touching the bar.

The hierarchy is what tells clients apart, so the labels stop trying to. A
submenu is named for the repository its clients work in
(:attr:`ClientIdentity.menu_label`); a leaf is named for the command alone
— ``Beads``, not ``lux · lux · #4b97 Beads``.

A member that registered no command -- the agent session -- is listed by its
own name below the group's commands; the Hub answers that entry itself. A
leaf's id is the owning connection and the callback joined into one wire id
(:class:`CallbackInvocation`), so a click on a leaf round-trips to exactly the
applet that registered it — even when its sibling registered the entry next to it.
"""

from __future__ import annotations

from threading import Lock
from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.client_submenu import ClientSubmenu
from punt_lux.hub.item_labels import ItemLabels
from punt_lux.hub.project_labels import ProjectLabels
from punt_lux.wire.model.menu_models import Menu

if TYPE_CHECKING:
    from collections.abc import Iterable

    from punt_lux.hub.hub_clients import HubClientRegistry
    from punt_lux.hub.named_sessions import NamedGroup, NamedSessions
    from punt_lux.hub.project_key import ProjectKey
    from punt_lux.wire.model.menu_models import MenuEntry

__all__ = ["CallbackMenu", "CallbackMenuReplica"]

# The one menu every client's commands live under.
_PROJECTS_LABEL = "Projects"


@final
class CallbackMenu:
    """Compose ``Projects ▸ <client> ▸ <command>`` from the live sessions.

    It remembers the titles and command labels it has handed out, so a label
    holds from one read to the next while its owner is listed.
    """

    _titles: ProjectLabels
    _items: dict[ProjectKey, ItemLabels]
    __slots__ = ("_items", "_titles")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._titles = ProjectLabels()
        self._items = {}
        return self

    def read(self, clients: NamedSessions) -> list[Menu]:
        """Return the ``Projects`` menu the named live clients' commands contribute.

        Naming and membership answer different questions, and the read this is
        given has already answered the first. Every live *identified* client is
        named, whether or not it holds a command right now; only those holding
        one get a submenu, and sibling applets in one session get one submenu
        together (DES-067).

        With no client holding a command there is no menu at all, because the
        menu is composed from clients rather than kept as an empty fixture.
        Submenus are ordered by label so the bar is stable across reads.
        """
        groups = list(clients.commanding_groups())
        titles = self._titles.of(groups)
        self._items = self._kept_items(groups)
        return self._clients_menu(
            ClientSubmenu(title, group.members, self._items[group.key])
            for group, title in zip(groups, titles, strict=True)
        )

    def _kept_items(self, groups: list[NamedGroup]) -> dict[ProjectKey, ItemLabels]:
        """Return each listed project's item labels, new for one not seen before."""
        return {g.key: self._items.get(g.key) or ItemLabels() for g in groups}

    @staticmethod
    def _clients_menu(submenus: Iterable[ClientSubmenu]) -> list[Menu]:
        """Return the one ``Projects`` menu over *submenus*, or nothing when empty."""
        ordered = sorted(submenus, key=lambda submenu: submenu.label)
        if not ordered:
            return []
        clients: list[MenuEntry] = [submenu.menu() for submenu in ordered]
        return [Menu(label=_PROJECTS_LABEL, items=clients)]


@final
class CallbackMenuReplica:
    """The replicator's read of the live Projects menu, as wire.

    Reads the live sessions fresh on each send and composes them through
    :class:`CallbackMenu`, so the display always receives the clients in lease at
    send time — the read-at-send discipline the agent bar uses. The names arrive on
    that same read from the registry the Hub's own ``list_menus`` reads, so the two
    can never disagree about which client is ``lux (2)``.
    """

    _clients: HubClientRegistry
    _menu: CallbackMenu
    _lock: Lock
    __slots__ = ("_clients", "_lock", "_menu")

    def __new__(cls, clients: HubClientRegistry) -> Self:
        self = super().__new__(cls)
        self._clients = clients
        self._menu = CallbackMenu()
        self._lock = Lock()
        return self

    def callback_menus(self) -> list[Menu]:
        """Return the ``Projects`` menu built from one read of the named clients.

        The snapshot is taken under this lock, so a reader that snapshotted
        earlier is numbered earlier. The registry's lock is the only one taken
        inside it, and the registry never calls back into this class.
        """
        with self._lock:
            return self._menu.read(self._clients.named_sessions())

    def callback_menu_wire(self) -> list[dict[str, object]]:
        """Return the ``Projects`` menu as wire payloads, read as above."""
        with self._lock:
            menus = self._menu.read(self._clients.named_sessions())
        return [menu.to_wire() for menu in menus]
