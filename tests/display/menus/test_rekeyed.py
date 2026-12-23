"""A menu shows, and binds, the chord the keymap gives each item."""

from __future__ import annotations

from typing import TYPE_CHECKING

from punt_lux.display.keys.chord import Chord, Platform
from punt_lux.display.keys.hub_item_chords import HubItemChords
from punt_lux.display.keys.key_layout import KeyLayout
from punt_lux.display.keys.key_map import MenuFire
from punt_lux.display.menus import MenuItem, MenuSeparator, Submenu
from tests.menu_doubles import ignore

if TYPE_CHECKING:
    from punt_lux.display.keys.key_map import KeyMap


def _projects() -> Submenu:
    return Submenu(
        "Projects",
        [
            MenuItem("New terminal##hub", ignore, shortcut="Mod+Return"),
            MenuSeparator(),
            MenuItem("Notes##hub", ignore, shortcut="Mod+N"),
        ],
    )


def _rebound() -> KeyLayout:
    return KeyLayout.requested(Platform.OTHER, {"new-terminal": "Mod+K"})


def _bound(chords: HubItemChords, layout: KeyLayout) -> KeyMap:
    declared = [b.shortcut for b in _projects().bindings()]
    return layout.keymap().with_menu(chords.applied(declared))


def test_a_named_item_shows_the_keymap_chord_not_the_one_the_hub_declared() -> None:
    chords = _rebound().hub_chords()
    shown = {
        b.shortcut.label: b.shortcut.shortcut
        for b in _projects().rekeyed(chords).bindings()
    }
    assert shown == {"New terminal": "Mod+K", "Notes": "Mod+N"}


def test_a_named_item_binds_the_keymap_chord() -> None:
    layout = _rebound()
    bound = _bound(layout.hub_chords(), layout)
    assert bound.resolve(Chord.lux("K")) == MenuFire("New terminal##hub")
    assert bound.resolve(Chord.lux("N")) == MenuFire("Notes##hub")


def test_the_old_chord_of_a_named_item_fires_nothing() -> None:
    layout = _rebound()
    resolved = _bound(layout.hub_chords(), layout).resolve(Chord.lux("Return"))
    assert not isinstance(resolved, MenuFire)


def test_an_item_the_keymap_does_not_name_keeps_its_declared_shortcut() -> None:
    chords = KeyLayout.defaults(Platform.OTHER).hub_chords()
    shown = {
        b.shortcut.label: b.shortcut.shortcut
        for b in _projects().rekeyed(chords).bindings()
    }
    assert shown["Notes"] == "Mod+N"
