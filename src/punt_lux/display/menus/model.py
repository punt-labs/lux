"""The menu model — the one description of the menu the display renders.

A :class:`MenuModel` is the whole menu: the display's own menus, the bars an
agent submitted with ``set_menu``, and the ``Projects`` menu the Hub composes
— one submenu per live client — in that order. Every surface that shows
menus renders this one object, so no surface can hold a menu another cannot.

A menu is a menu at any depth: :class:`Submenu` holds entries, and an entry
may itself be a :class:`Submenu`, so the Hub's nesting arrives without a
second type. A replicated menu becomes a :class:`Submenu` through
:meth:`Submenu.from_wire`, which takes the checked :class:`WireMenu` rather
than the payload it came from -- fields were narrowed at the boundary
(:mod:`punt_lux.display.menus.wire`), so nothing here re-checks a type.
Turning that wire data into entries is :mod:`punt_lux.display.menus.wire_decode`'s
job (PY-IC-6): this module holds a label and renders entries, nothing more.

``imgui`` is typed ``Any``: imgui_bundle ships no type stubs.
"""

from __future__ import annotations

from functools import partial
from itertools import chain
from operator import attrgetter
from typing import TYPE_CHECKING, Any, Self, cast, final

from punt_lux.display.menus.distinct_text import DistinctText
from punt_lux.display.menus.entries import MenuItem
from punt_lux.display.menus.wire_decode import WireMenuDecoder

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Sequence

    from punt_lux.display.menus.entries import MenuEntry
    from punt_lux.display.menus.menu_click import MenuHandlers
    from punt_lux.display.menus.project_ref import ProjectGroup
    from punt_lux.display.menus.wire import WireMenu

__all__ = ["MenuModel", "Submenu"]


@final
class Submenu:
    """A labeled menu over an ordered list of entries."""

    _label: str
    _entries: tuple[MenuEntry, ...]
    _host: str
    _project: ProjectGroup | None
    __slots__ = ("_entries", "_host", "_label", "_project")

    def __new__(
        cls,
        label: str,
        entries: Sequence[MenuEntry],
        host: str = "",
        project: ProjectGroup | None = None,
    ) -> Self:
        self = super().__new__(cls)
        self._label = label
        self._entries = tuple(entries)
        self._host = host
        self._project = project
        return self

    @classmethod
    def from_wire(cls, menu: WireMenu, handlers: MenuHandlers) -> Self:
        """Build a replicated menu keyed by Hub, owner, and label.

        A ``frame_id`` leaf raises its frame first (DES-088); every leaf click
        emits one ``action="menu"`` invocation.
        """
        decoder = WireMenuDecoder(handlers, cls.from_wire)
        label = menu.imgui_label(handlers.hub.wire_token)
        project = menu.project(handlers.hub)
        return cls(label, list(decoder.entries(menu)), menu.host, project)

    @classmethod
    def joined(cls, menus: Iterable[Self]) -> list[Self]:
        """Merge menus that read the same into one, in first-seen order.

        Each Hub composes a complete ``Projects`` menu of its own, so several Hubs
        would otherwise draw several top-level menus of one name. Entries keep the
        handlers of the Hub that sent them.
        """
        by_label: dict[str, list[Self]] = {}
        for menu in menus:
            by_label.setdefault(menu.label, []).append(menu)
        return [cls._merged(group, group[0].label) for group in by_label.values()]

    @classmethod
    def _merged(cls, group: list[Self], label: str) -> Self:
        """Return *group* as one menu headed *label*, holding the entries of all.

        Submenus of one project across the group are one project's, relayed by
        several Hubs, and become one submenu; commands that read the same are
        numbered.
        """
        if len(group) == 1:
            return group[0]
        entries = chain.from_iterable(m.entries for m in group)
        first = group[0]
        return cls(
            label,
            cls._counted(cls._folded(entries)),
            first._host,
            first._project,
        )

    @classmethod
    def _folded(cls, entries: Iterable[MenuEntry]) -> list[MenuEntry]:
        """Return *entries* with each project's submenus merged into one."""
        slots: dict[object, list[MenuEntry]] = {}
        for index, entry in enumerate(entries):
            slots.setdefault(cls._slot_of(index, entry), []).append(entry)
        return list(map(cls._joined_slot, slots.values()))

    @staticmethod
    def _slot_of(index: int, entry: MenuEntry) -> object:
        """Return what *entry* is merged by: its project if a submenu, else itself."""
        if isinstance(entry, Submenu) and entry._project is not None:
            return entry._project
        return index

    @classmethod
    def _joined_slot(cls, slot: list[MenuEntry]) -> MenuEntry:
        """Return the one entry a slot stands for: its submenus merged, or the leaf."""
        if isinstance(slot[0], Submenu):
            group = cast("list[Self]", slot)
            return cls._merged(group, group[0]._label)
        return slot[0]

    @classmethod
    def _counted(cls, entries: list[MenuEntry]) -> list[MenuEntry]:
        """Return *entries* with commands that read the same numbered, oldest first."""
        items = cls._items(entries)
        labels = DistinctText.ordinals(map(attrgetter("label"), items))
        ordinals = dict(zip(map(id, items), labels, strict=True))
        return list(map(partial(cls._numbered, ordinals), entries))

    @staticmethod
    def _items(entries: list[MenuEntry]) -> list[MenuItem]:
        """Return the commands among *entries*, in order."""
        return [entry for entry in entries if isinstance(entry, MenuItem)]

    @staticmethod
    def _numbered(ordinals: dict[int, int], entry: MenuEntry) -> MenuEntry:
        """Return *entry* at its ordinal if it is a command; anything else stays."""
        if isinstance(entry, MenuItem):
            return entry.counted(ordinals[id(entry)])
        return entry

    @property
    def host(self) -> str:
        """Return the machine this submenu's clients declared, or ``""``."""
        return self._host

    def retitled(self, titles: Iterator[str]) -> Self:
        """Return this menu with each nested submenu's shown title taken from *titles*.

        Titles are consumed in the order the submenus appear, so a caller that has
        numbered or prefixed every submenu of several menus hands each menu its share.
        """
        return type(self)(
            self._label,
            [self._retitling(entry, titles) for entry in self._entries],
            self._host,
            self._project,
        )

    @staticmethod
    def _retitling(entry: MenuEntry, titles: Iterator[str]) -> MenuEntry:
        """Return *entry* with its next title if it is a submenu; leaves stay."""
        return entry.titled(next(titles)) if isinstance(entry, Submenu) else entry

    def titled(self, title: str) -> Self:
        """Return this submenu showing *title*, keeping its hidden id salt.

        *title* is an ImGui label already guarded by :class:`MenuHiddenId`.
        """
        salt = "".join(self._label.partition("##")[1:])
        return type(self)(f"{title}{salt}", self._entries, self._host, self._project)

    @property
    def label(self) -> str:
        """Return the title this menu shows -- the part before any ``##`` salt."""
        return self._label.split("##", 1)[0].replace(chr(0x200B), "")

    @property
    def entries(self) -> tuple[MenuEntry, ...]:
        """Return the entries under this menu, in display order."""
        return self._entries

    def render(self, imgui: Any, id_suffix: str = "") -> bool:
        """Render the menu, reporting any entry activation.

        *id_suffix* (never shown) separates the two surfaces' ImGui ids.
        """
        if not imgui.begin_menu(f"{self._label}{id_suffix}"):
            return False
        try:
            return self._render_entries(imgui)
        finally:
            imgui.end_menu()

    def _render_entries(self, imgui: Any) -> bool:
        """Render every entry — all of them, whatever an earlier one returned."""
        fired = False
        for entry in self._entries:
            fired = entry.render(imgui) or fired
        return fired


@final
class MenuModel:
    """Every menu the display shows, in the order they appear."""

    _sections: tuple[Submenu, ...]
    __slots__ = ("_sections",)

    def __new__(cls, sections: Sequence[Submenu]) -> Self:
        self = super().__new__(cls)
        self._sections = tuple(sections)
        return self

    @property
    def sections(self) -> tuple[Submenu, ...]:
        """Return the top-level menus, in display order."""
        return self._sections

    def render(self, imgui: Any, id_suffix: str = "") -> bool:
        """Render every menu, returning whether any item was activated."""
        fired = False
        for section in self._sections:
            fired = section.render(imgui, id_suffix) or fired
        return fired
