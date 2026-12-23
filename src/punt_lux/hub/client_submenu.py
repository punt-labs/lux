"""ClientSubmenu — one client group's place in the callback menu.

A group is listed under one top-level menu (:class:`TopMenu`): ``Projects`` for a
repository, ``Services`` for a machine-wide daemon, the terminal daemon included,
which sits in its host's submenu. A submenu is one group's name over its members'
callbacks, plus one entry for each member that registered none, which the Hub
answers itself. Two entries that would read the same are numbered, ``Notes`` and
``Notes (2)`` (DES-103).
"""

from __future__ import annotations

from itertools import chain
from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.member_entries import MemberEntries
from punt_lux.wire.model.menu_models import Menu

if TYPE_CHECKING:
    from punt_lux.hub.item_labels import ItemLabels
    from punt_lux.hub.named_sessions import NamedGroup
    from punt_lux.wire.model.menu_models import MenuEntry

__all__ = ["ClientSubmenu"]


@final
class ClientSubmenu:
    """One submenu: a group's name over what its members contribute."""

    _label: str
    _group: NamedGroup
    _items: ItemLabels
    __slots__ = ("_group", "_items", "_label")

    def __new__(cls, label: str, group: NamedGroup, items: ItemLabels) -> Self:
        self = super().__new__(cls)
        self._label = label
        self._group = group
        self._items = items
        return self

    @property
    def label(self) -> str:
        """The name this submenu shows."""
        return self._label

    def menu(self) -> Menu:
        """Build the submenu with each member's entries in label order."""
        return Menu(
            label=self._label,
            items=self._ordered(),
            host=self._group.host,
            project=self._group.key.identity,
            base=self._group.project,
        )

    def _ordered(self) -> list[MenuEntry]:
        """Return the menu contributions in label order, same labels numbered."""
        actions = chain.from_iterable(
            MemberEntries(m).actions() for m in self._group.members
        )
        return list(self._items.numbered(actions))
