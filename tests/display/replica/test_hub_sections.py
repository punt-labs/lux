"""HubSections: the Hubs' menus as clickable sections, keyed once per change."""

from __future__ import annotations

from punt_lux.display.keys.chord import Platform
from punt_lux.display.keys.key_layout import KeyLayout
from punt_lux.display.replica.hub_sections import HubSections
from punt_lux.display.replica.replicated_menus import ReplicatedMenus
from punt_lux.wire.model.identity import HubId
from tests.menu_doubles import callback_leaf_id, ignore

_NEW_TERMINAL = {
    "label": "Projects",
    "items": [
        {
            "label": "New terminal",
            "id": callback_leaf_id("terminal"),
            "shortcut": "Mod+Return",
        },
        {"label": "Notes", "id": callback_leaf_id("notes"), "shortcut": "Mod+N"},
    ],
}


def _sections(entries: dict[str, str]) -> tuple[HubSections, ReplicatedMenus]:
    layout = KeyLayout.requested(Platform.OTHER, entries)
    menus = ReplicatedMenus()
    menus.replace_callback_menus([_NEW_TERMINAL], HubId.stub())
    return HubSections(ignore, ignore, layout.hub_chords()), menus


def _shown(sections: HubSections, menus: ReplicatedMenus) -> list[str]:
    return [b.shortcut.shortcut for s in sections.of(menus) for b in s.bindings()]


def test_a_named_item_shows_the_chord_the_keymap_gave_it() -> None:
    sections, menus = _sections({"new-terminal": "Mod+Y"})
    assert _shown(sections, menus) == ["Mod+Y", "Mod+N"]


def test_the_sections_are_not_rebuilt_while_the_menus_are_unchanged() -> None:
    sections, menus = _sections({"new-terminal": "Mod+Y"})
    assert sections.of(menus) is sections.of(menus)


def test_the_sections_are_rebuilt_when_the_menus_are_replaced() -> None:
    sections, menus = _sections({"new-terminal": "Mod+Y"})
    before = sections.of(menus)
    menus.replace_callback_menus([_NEW_TERMINAL], HubId.stub())
    assert sections.of(menus) is not before
