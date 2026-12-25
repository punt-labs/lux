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

from typing import TYPE_CHECKING, Any, Self, final

from punt_lux.display.menus.name_ink import PlainInk
from punt_lux.display.menus.popup_frame import PopupFrame
from punt_lux.display.menus.wire_decode import WireMenuDecoder

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from punt_lux.display.keys.hub_item_chords import HubItemChords
    from punt_lux.display.keys.key_map import MenuBinding
    from punt_lux.display.menus.entries import MenuEntry, MenuItem
    from punt_lux.display.menus.menu_click import MenuHandlers
    from punt_lux.display.menus.name_ink import NameInk
    from punt_lux.display.menus.wire import WireMenu

__all__ = ["MenuModel", "Submenu"]

_PLAIN = PlainInk()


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
        return cls(menu.imgui_label(handlers.hub), list(decoder.entries(menu)))

    @property
    def label(self) -> str:
        """Return the title this menu shows -- the part before any ``##`` salt."""
        return self._label.split("##", 1)[0].replace(chr(0x200B), "")

    @property
    def entries(self) -> tuple[MenuEntry, ...]:
        """Return the entries under this menu, in display order."""
        return self._entries

    def rekeyed(self, chords: HubItemChords) -> Self:
        """Return this menu with every item showing the chord ``chords`` gives it."""
        return type(self)(
            self._label, [entry.rekeyed(chords) for entry in self._entries]
        )

    def items(self) -> Iterator[MenuItem]:
        """Yield every clickable line under this menu, at any depth."""
        for entry in self._entries:
            yield from entry.items()

    def bindings(self) -> Iterator[MenuBinding]:
        """Yield every shortcut under this menu, at any depth, with its action."""
        for entry in self._entries:
            yield from entry.bindings()

    def render(self, imgui: Any, id_suffix: str = "", ink: NameInk = _PLAIN) -> bool:
        """Render the menu, reporting any entry activation.

        *id_suffix* (never shown) separates the two surfaces' ImGui ids; *ink*
        colours the menu's own name, not its entries.
        """
        imgui_id = f"{self._label}{id_suffix}"
        frame = PopupFrame(imgui)
        with frame.opening(), ink.over(self.label, imgui_id):
            opened = imgui.begin_menu(imgui_id)
        if not opened:
            return False
        try:
            with frame.items():
                return self._render_entries(self._entries, imgui)
        finally:
            imgui.end_menu()

    def __repr__(self) -> str:
        """Return the title and entries, for diagnostics."""
        return f"Submenu({self.label!r}, {list(self._entries)!r})"

    @staticmethod
    def _render_entries(entries: Sequence[MenuEntry], imgui: Any) -> bool:
        """Render every entry — all of them, whatever an earlier one returned."""
        fired = False
        for entry in entries:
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
