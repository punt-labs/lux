"""MenuMerge: join menus that read the same into one, at every depth."""

from __future__ import annotations

from itertools import chain
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.menus.distinct_text import DistinctText
from punt_lux.display.menus.held_item_labels import HeldItemLabels
from punt_lux.display.menus.wire import WireAction, WireMenu

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Sequence

    from punt_lux.display.menus.wire import WireEntry

__all__ = ["MenuMerge"]


@final
class MenuMerge:
    """Merge the submenus that are one thing, and number the commands that read alike.

    Menus of one label become one menu holding all their entries. Within it, the
    submenus the *slot* function maps to one slot become one submenu, whichever
    menu they came from, and so on below. The commands of every menu that results
    are numbered by what they read on screen, so one menu never shows two lines
    alike, and a command numbered before keeps its number (:class:`HeldItemLabels`).
    """

    _slot: Callable[[WireMenu], object]
    _below: MenuMerge | None
    _labels: HeldItemLabels
    __slots__ = ("_below", "_labels", "_slot")

    def __new__(
        cls,
        slot: Callable[[WireMenu], object],
        labels: HeldItemLabels,
        below: MenuMerge | None = None,
    ) -> Self:
        self = super().__new__(cls)
        self._slot = slot
        self._labels = labels
        self._below = below
        return self

    @classmethod
    def by_project(cls, labels: HeldItemLabels) -> Self:
        """Return a merge that joins submenus of one project, then of one title."""
        return cls(WireMenu.owned_project, labels, cls(cls._title, labels))

    @staticmethod
    def _title(menu: WireMenu) -> object:
        """Return what a nested submenu is merged by: the title as it reads."""
        return DistinctText.visible(menu.label)

    def joined_by_label(self, menus: Iterable[WireMenu]) -> list[WireMenu]:
        """Return *menus* with those sharing a label merged, in first-seen order."""
        by_label: dict[str, list[WireMenu]] = {}
        for menu in menus:
            by_label.setdefault(menu.label, []).append(menu)
        return [self.joined(group, (label,)) for label, group in by_label.items()]

    def joined(self, menus: Sequence[WireMenu], path: tuple[object, ...]) -> WireMenu:
        """Return *menus*, which share a label, as the one menu at *path*."""
        entries = chain.from_iterable(menu.entries for menu in menus)
        folded = self._folded(entries, path)
        return menus[0].joined_with(self._numbered(path, folded))

    def _folded(
        self, entries: Iterable[WireEntry], path: tuple[object, ...]
    ) -> list[WireEntry]:
        """Return *entries* with each slot's submenus merged; anything else stays."""
        slots: dict[object, list[WireEntry]] = {}
        for index, entry in enumerate(entries):
            slots.setdefault(self._slot_of(index, entry), []).append(entry)
        return [self._one(slot, path) for slot in slots.values()]

    def _slot_of(self, index: int, entry: WireEntry) -> object:
        """Return what *entry* is merged by: its slot if a submenu, else itself."""
        if isinstance(entry, WireMenu):
            return ("menu", self._slot(entry))
        return ("line", index)

    def _one(self, slot: list[WireEntry], path: tuple[object, ...]) -> WireEntry:
        """Return the one entry a slot stands for."""
        first = slot[0]
        if not isinstance(first, WireMenu):
            return first
        menus = [entry for entry in slot if isinstance(entry, WireMenu)]
        return (self._below or self).joined(menus, (*path, self._slot(first)))

    def _numbered(
        self, path: tuple[object, ...], entries: list[WireEntry]
    ) -> list[WireEntry]:
        """Return *entries* with the commands that read alike numbered."""
        actions = [entry for entry in entries if isinstance(entry, WireAction)]
        ordinals = dict(
            zip(map(id, actions), self._labels.numbered(path, actions), strict=True)
        )
        return [
            entry.counted(ordinals[id(entry)])
            if isinstance(entry, WireAction)
            else entry
            for entry in entries
        ]
