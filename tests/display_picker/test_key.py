"""The panel's key is in the key layout: listed, and changed by a keymap file."""

from __future__ import annotations

import pytest

from punt_lux.display.keys.chord import Chord, Modifier, Platform
from punt_lux.display.keys.display_command import DisplayCommand
from punt_lux.display.keys.key_layout import KeyLayout


@pytest.mark.parametrize(
    ("platform", "shown"),
    [(Platform.OTHER, "Ctrl+Shift+Alt+Return"), (Platform.MAC, "Cmd+Alt+Return")],
)
def test_the_keys_panel_lists_it(platform: Platform, shown: str) -> None:
    rows = {
        entry.label: entry.chord
        for group in KeyLayout.defaults(platform).listing()
        for entry in group.entries
    }
    assert rows["New Terminal On..."] == shown


def test_a_keymap_file_changes_it() -> None:
    layout = KeyLayout.requested(Platform.OTHER, {"pick-terminal": "Mod+Y"})

    assert layout.refusals == ()
    assert layout.keymap().resolve(Chord.lux("Y")) is DisplayCommand.PICK_TERMINAL
    old = Chord("Return", frozenset({Modifier.LUX, Modifier.ALT}))
    assert layout.keymap().resolve(old) is not DisplayCommand.PICK_TERMINAL
