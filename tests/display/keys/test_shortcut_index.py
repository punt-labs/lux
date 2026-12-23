"""ShortcutIndex: Hub menu items with a shortcut are found, cached and fired."""

from __future__ import annotations

import pytest

from punt_lux.display.keys.hub_item_chords import HubItemChords
from punt_lux.display.keys.key_map import MenuShortcut
from punt_lux.display.keys.shortcut_index import ShortcutIndex
from punt_lux.display.menus.entries import MenuItem, MenuSeparator
from punt_lux.display.menus.model import Submenu


class _Menus:
    def __init__(self, sections: list[Submenu]) -> None:
        self.sections = sections
        self.callback_menus: tuple[object, ...] = ()
        self.agent_menus: tuple[object, ...] = ()
        self.decodes = 0

    def hub_sections(self) -> list[Submenu]:
        self.decodes += 1
        return self.sections


def _menus(fired: list[str]) -> _Menus:
    new = MenuItem(
        "New terminal##t", lambda: fired.append("new"), shortcut="Mod+Return"
    )
    plain = MenuItem("About", lambda: fired.append("about"))
    return _Menus([Submenu("Terminals", [new, MenuSeparator(), plain])])


def test_only_items_with_a_shortcut_are_indexed() -> None:
    index = ShortcutIndex(_menus([]), HubItemChords({}))
    assert index.shortcuts() == (MenuShortcut("New terminal##t", "Mod+Return"),)


def test_a_disabled_item_with_a_shortcut_is_not_indexed() -> None:
    fired: list[str] = []
    off = MenuItem(
        "Close##c", lambda: fired.append("close"), shortcut="Mod+W", enabled=False
    )
    on = MenuItem("Open##o", lambda: fired.append("open"), shortcut="Mod+O")
    index = ShortcutIndex(_Menus([Submenu("File", [off, on])]), HubItemChords({}))
    assert index.shortcuts() == (MenuShortcut("Open##o", "Mod+O"),)


def test_a_disabled_item_cannot_fire_by_key() -> None:
    off = MenuItem("Close##c", lambda: None, shortcut="Mod+W", enabled=False)
    index = ShortcutIndex(_Menus([Submenu("File", [off])]), HubItemChords({}))
    index.shortcuts()
    with pytest.raises(KeyError):
        index.fire("Close##c")


def test_fire_runs_the_items_action() -> None:
    fired: list[str] = []
    index = ShortcutIndex(_menus(fired), HubItemChords({}))
    index.shortcuts()
    index.fire("New terminal##t")
    assert fired == ["new"]


def test_unchanged_menus_are_not_decoded_again() -> None:
    menus = _menus([])
    index = ShortcutIndex(menus, HubItemChords({}))
    first = index.shortcuts()
    assert index.shortcuts() is first
    assert menus.decodes == 1


def test_changed_menus_are_indexed_again() -> None:
    menus = _menus([])
    index = ShortcutIndex(menus, HubItemChords({}))
    index.shortcuts()
    menus.agent_menus = (object(),)
    index.shortcuts()
    assert menus.decodes == 2
