"""KeyLayout lists every action's chord, grouped, as the user must press it."""

from __future__ import annotations

from punt_lux.display.keys.chord import Chord, Platform
from punt_lux.display.keys.display_command import DisplayCommand
from punt_lux.display.keys.key_action import KeyAction
from punt_lux.display.keys.key_layout import KeyLayout
from punt_lux.display.keys.key_map import KeyMap


def _shown(layout: KeyLayout) -> dict[str, str]:
    return {e.label: e.chord for g in layout.listing() for e in g.entries}


def test_the_default_chord_of_the_keys_panel_is_mod_k() -> None:
    keymap = KeyLayout.defaults(Platform.OTHER).keymap()
    assert keymap.resolve(Chord.lux("K")) is DisplayCommand.SHOW_KEYS


def test_the_default_chord_of_frame_names_is_mod_n() -> None:
    keymap: KeyMap = KeyLayout.defaults(Platform.OTHER).keymap()
    assert keymap.resolve(Chord.lux("N")) is DisplayCommand.TOGGLE_NAMES


def test_every_action_is_listed_once_under_a_group() -> None:
    groups = KeyLayout.defaults(Platform.OTHER).listing()
    labels = [e.label for g in groups for e in g.entries]
    rooms = [a for a in KeyAction if a.value.startswith(("room-", "to-room-"))]
    # The twenty Room keys take two lines, one per run of digits.
    assert len(labels) == len(set(labels)) == len(KeyAction) - len(rooms) + 2
    assert [g.title for g in groups] == [
        "Frames",
        "Focus",
        "Layout",
        "Rooms",
        "Display",
    ]


def test_chords_are_shown_as_pressed_on_each_platform() -> None:
    assert _shown(KeyLayout.defaults(Platform.OTHER))["Close Frame"] == "Ctrl+Shift+W"
    assert _shown(KeyLayout.defaults(Platform.MAC))["Close Frame"] == "Cmd+W"


def test_an_overridden_chord_is_listed_and_the_default_is_not() -> None:
    layout = KeyLayout.requested(Platform.OTHER, {"toggle-keys": "Mod+Alt+K"})
    shown = _shown(layout)
    assert shown["Keyboard shortcuts"] == "Ctrl+Shift+Alt+K"
    assert "Ctrl+Shift+K" not in shown.values()


def test_frame_names_is_listed_and_can_be_moved() -> None:
    layout = KeyLayout.requested(Platform.OTHER, {"toggle-names": "Mod+Alt+N"})
    assert _shown(layout)["Frame Names"] == "Ctrl+Shift+Alt+N"


def test_the_room_keys_show_as_one_line_each() -> None:
    shown = _shown(KeyLayout.defaults(Platform.OTHER))
    assert shown["Go to Room"] == "Ctrl+Shift+1 … 0"
    assert shown["Move to Room"] == "Alt+Shift+1 … 0"


def test_a_moved_room_key_lists_every_room_on_its_own_line() -> None:
    layout = KeyLayout.requested(Platform.OTHER, {"room-3": "Mod+Y"})
    shown = _shown(layout)
    assert "Go to Room" not in shown
    assert shown["Go to Room 3"] == "Ctrl+Shift+Y"
    assert shown["Go to Room 4"] == "Ctrl+Shift+4"
    assert shown["Move to Room"] == "Alt+Shift+1 … 0"
