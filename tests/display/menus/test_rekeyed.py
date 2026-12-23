"""A menu shows, and binds, the chord the keymap gives each item."""

from __future__ import annotations

from typing import TYPE_CHECKING

from punt_lux.display.keys.chord import Chord, Platform
from punt_lux.display.keys.hub_item_chords import HubItemChords
from punt_lux.display.keys.key_layout import KeyLayout
from punt_lux.display.keys.key_map import MenuFire
from punt_lux.display.menus import MenuItem, MenuSeparator, Submenu
from punt_lux.display.menus.menu_click import MenuHandlers
from punt_lux.display.menus.wire import WireAction, WireMenu
from punt_lux.wire.model.identity import HubId
from tests.menu_doubles import callback_leaf_id, ignore

if TYPE_CHECKING:
    from punt_lux.display.keys.key_map import KeyMap


def _projects() -> Submenu:
    return Submenu(
        "Projects",
        [
            MenuItem(
                "New terminal##hub",
                ignore,
                shortcut="Mod+Return",
                item_id=callback_leaf_id("terminal"),
            ),
            MenuSeparator(),
            MenuItem(
                "Notes##hub",
                ignore,
                shortcut="Mod+N",
                item_id=callback_leaf_id("notes"),
            ),
        ],
    )


def _rebound() -> KeyLayout:
    return KeyLayout.requested(Platform.OTHER, {"new-terminal": "Mod+K"})


def _bound(chords: HubItemChords, layout: KeyLayout) -> KeyMap:
    shown = [b.shortcut for b in _projects().rekeyed(chords).bindings()]
    return layout.keymap().with_menu(shown)


def test_a_named_item_shows_the_keymap_chord_not_the_one_the_hub_declared() -> None:
    chords = _rebound().hub_chords()
    shown = [b.shortcut.shortcut for b in _projects().rekeyed(chords).bindings()]
    assert shown == ["Mod+K", "Mod+N"]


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
    shown = [b.shortcut.shortcut for b in _projects().rekeyed(chords).bindings()]
    assert shown == ["Mod+Return", "Mod+N"]


def _two_machines() -> Submenu:
    """The Terminals menu the Display builds when two machines each offer one."""
    handlers = MenuHandlers(ignore, ignore, HubId.stub())
    led = [
        WireMenu(
            "Terminals",
            [
                WireAction(
                    "New terminal",
                    callback_leaf_id("terminal", f"pty-{host}"),
                    shortcut="Mod+Return",
                )
            ],
        ).with_lines_led_by(host)
        for host in ("mac", "pc")
    ]
    return Submenu(
        "Terminals",
        [e for menu in led for e in Submenu.from_wire(menu, handlers).entries],
    )


def test_the_machine_lead_renames_the_item_the_rebind_must_still_find() -> None:
    labels = [b.shortcut.item_key for b in _two_machines().bindings()]
    assert all("mac :: New terminal" in k or "pc :: New terminal" in k for k in labels)


def test_the_rebind_applies_to_every_machines_new_terminal() -> None:
    chords = _rebound().hub_chords()
    shown = [b.shortcut.shortcut for b in _two_machines().rekeyed(chords).bindings()]
    assert shown == ["Mod+K", "Mod+K"]
