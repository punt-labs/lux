"""ShortcutIndex -- the Hub items that declared a shortcut, found once per change."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, Self, final

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from punt_lux.display.keys.hub_item_chords import HubItemChords
    from punt_lux.display.keys.key_map import MenuShortcut
    from punt_lux.display.menus.model import Submenu

__all__ = ["HubMenus", "ShortcutIndex"]


class HubMenus(Protocol):
    """The menus the Hubs sent, as the shortcut index reads them."""

    @property
    def callback_menus(self) -> Sequence[object]:
        """Return the Projects submenus as sent."""
        ...

    @property
    def agent_menus(self) -> Sequence[object]:
        """Return the agent menus as sent."""
        ...

    def hub_sections(self) -> Sequence[Submenu]:
        """Return the Hub menus decoded for their clicks."""
        ...


@final
class ShortcutIndex:
    """Remember the shortcut items of the menus last read, and fire one by key.

    Each item carries the shortcut the keymap gives it, not the one it declared.

    The same ``shortcuts`` tuple comes back until the menus change, so whoever
    binds keys from it rebuilds its map on a change and not every frame.
    """

    _menus: HubMenus
    _hub_chords: HubItemChords
    _signature: tuple[object, ...]
    _actions: dict[str, Callable[[], None]]
    _shortcuts: tuple[MenuShortcut, ...]
    __slots__ = ("_actions", "_hub_chords", "_menus", "_shortcuts", "_signature")

    def __new__(cls, menus: HubMenus, hub_chords: HubItemChords) -> Self:
        self = super().__new__(cls)
        self._menus = menus
        self._hub_chords = hub_chords
        self._signature = ()
        self._actions = {}
        self._shortcuts = ()
        return self

    def shortcuts(self) -> tuple[MenuShortcut, ...]:
        """Return each Hub item's shortcut, indexing again when the menus changed."""
        signature = (self._menus.callback_menus, *self._menus.agent_menus)
        if not self._same_as_last(signature):
            self._signature = signature
            bindings = [b for s in self._menus.hub_sections() for b in s.bindings()]
            self._actions = {b.shortcut.item_key: b.action for b in bindings}
            self._shortcuts = self._hub_chords.applied(b.shortcut for b in bindings)
        return self._shortcuts

    def _same_as_last(self, signature: tuple[object, ...]) -> bool:
        """Return whether ``signature`` holds the very menus last indexed."""
        last = self._signature
        return len(signature) == len(last) and all(
            a is b for a, b in zip(signature, last, strict=True)
        )

    def fire(self, item_key: str) -> None:
        """Fire the item ``item_key`` as a click on it would."""
        self._actions[item_key]()
