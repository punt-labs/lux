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

from itertools import chain
from typing import TYPE_CHECKING, Any, Self, final

from punt_lux.display.menus.wire_decode import WireMenuDecoder

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from punt_lux.display.menus.entries import MenuEntry
    from punt_lux.display.menus.menu_click import MenuHandlers
    from punt_lux.display.menus.wire import WireMenu

__all__ = ["MenuModel", "Submenu"]


@final
class Submenu:
    """A labeled menu over an ordered list of entries."""

    _label: str
    _entries: tuple[MenuEntry, ...]
    __slots__ = ("_entries", "_label")

    def __new__(cls, label: str, entries: Sequence[MenuEntry]) -> Self:
        self = super().__new__(cls)
        self._label = label
        self._entries = tuple(entries)
        return self

    @classmethod
    def from_wire(cls, menu: WireMenu, handlers: MenuHandlers) -> Self:
        """Build a replicated menu keyed by Hub, owner, and label.

        A ``frame_id`` leaf raises its frame first (DES-088); every leaf click
        emits one ``action="menu"`` invocation.
        """
        decoder = WireMenuDecoder(handlers, cls.from_wire)
        label = menu.imgui_label(handlers.hub.wire_token)
        return cls(label, list(decoder.entries(menu)))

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
        return [cls._merged(group) for group in by_label.values()]

    @classmethod
    def _merged(cls, group: list[Self]) -> Self:
        """Return *group* as one menu: the entries of all, the title of the first."""
        if len(group) == 1:
            return group[0]
        return cls(group[0].label, list(chain.from_iterable(m.entries for m in group)))

    def hosted(self, host: str) -> Self:
        """Return this menu with each submenu's title led by *host* and `` :: ``.

        A submenu already naming its machine (``okinos :: lux``) keeps its title.
        The ImGui id salt stays on the end, so ids stay unique.
        """
        return type(self)(
            self._label,
            [self._hosting(entry, f"{host} :: ") for entry in self._entries],
        )

    @staticmethod
    def _hosting(entry: MenuEntry, lead: str) -> MenuEntry:
        """Return *entry*, led by *lead* if it is a submenu; leaves stay as sent."""
        return entry.titled(lead) if isinstance(entry, Submenu) else entry

    def titled(self, lead: str) -> Self:
        """Return this submenu with *lead* in front of its title, unless it has one."""
        if " :: " in self.label:
            return self
        return type(self)(f"{lead}{self._label}", self._entries)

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
