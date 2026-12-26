"""KeyLayout: defaults per platform, file entries laid over them, refusals reported."""

from __future__ import annotations

import pytest

from punt_lux.display.keys.chord import Chord, Modifier, Platform
from punt_lux.display.keys.key_action import KeyAction
from punt_lux.display.keys.key_layout import KeyLayout
from punt_lux.display.tiling.tile_action import (
    MoveToRoom,
    NameRoom,
    RenameTerminal,
    SwitchRoom,
    TileAction,
)


@pytest.fixture(params=list(Platform))
def platform(request: pytest.FixtureRequest) -> Platform:
    return Platform(request.param)


def test_defaults_bind_every_action_once(platform: Platform) -> None:
    layout = KeyLayout.defaults(platform)
    assert set(layout.chords) == set(KeyAction)
    assert len(set(layout.chords.values())) == len(KeyAction)


def test_every_action_but_the_hub_and_display_ones_is_a_tile_action() -> None:
    others = {
        KeyAction.NEW_TERMINAL,
        KeyAction.PICK_TERMINAL,
        KeyAction.TOGGLE_KEYS,
        KeyAction.TOGGLE_NAMES,
        KeyAction.UNDOCK_FRAME,
    }
    targets = {a.target for a in KeyAction if a not in others}
    rooms = {kind(n) for kind in (SwitchRoom, MoveToRoom) for n in range(1, 11)}
    assert targets == set(TileAction) | rooms | {NameRoom(), RenameTerminal()}


def test_an_entry_rebinds_its_action_and_leaves_the_rest(platform: Platform) -> None:
    layout = KeyLayout.requested(platform, {"new-terminal": "Mod+Y"})
    assert layout.chords[KeyAction.NEW_TERMINAL] == Chord.lux("Y")
    assert layout.chords[KeyAction.CLOSE] == Chord.lux("W")
    assert layout.refusals == ()


def test_an_entry_may_use_any_modifier_set(platform: Platform) -> None:
    layout = KeyLayout.requested(platform, {"close": "Mod+Alt+Q"})
    assert layout.chords[KeyAction.CLOSE] == Chord(
        "Q", frozenset({Modifier.LUX, Modifier.ALT})
    )


def test_a_chord_taken_by_a_default_is_refused_and_the_default_stays(
    platform: Platform,
) -> None:
    layout = KeyLayout.requested(platform, {"close": "Mod+T"})
    assert layout.chords[KeyAction.CLOSE] == Chord.lux("W")
    assert [r.entry for r in layout.refusals] == ["close"]
    assert "toggle-float" in layout.refusals[0].reason


def test_a_chord_given_to_two_entries_refuses_both(platform: Platform) -> None:
    layout = KeyLayout.requested(platform, {"close": "Mod+X", "toggle-float": "Mod+X"})
    assert layout.chords[KeyAction.CLOSE] == Chord.lux("W")
    assert layout.chords[KeyAction.TOGGLE_FLOAT] == Chord.lux("T")
    assert sorted(r.entry for r in layout.refusals) == ["close", "toggle-float"]


def test_two_actions_may_swap_chords(platform: Platform) -> None:
    layout = KeyLayout.requested(platform, {"close": "Mod+T", "toggle-float": "Mod+W"})
    assert layout.chords[KeyAction.CLOSE] == Chord.lux("T")
    assert layout.chords[KeyAction.TOGGLE_FLOAT] == Chord.lux("W")
    assert layout.refusals == ()


def test_an_unknown_action_name_is_refused(platform: Platform) -> None:
    layout = KeyLayout.requested(platform, {"teleport": "Mod+K"})
    assert [r.entry for r in layout.refusals] == ["teleport"]
    assert layout.chords == KeyLayout.defaults(platform).chords


@pytest.mark.parametrize("text", ["", "Hyper+K", "Mod+", "Mod+Nonsense", 7])
def test_an_unreadable_chord_is_refused(platform: Platform, text: object) -> None:
    layout = KeyLayout.requested(platform, {"close": text})
    assert [r.entry for r in layout.refusals] == ["close"]
    assert layout.chords[KeyAction.CLOSE] == Chord.lux("W")


@pytest.mark.parametrize("key", ["C", "V"])
def test_the_terminals_clipboard_chords_are_refused(
    platform: Platform, key: str
) -> None:
    layout = KeyLayout.requested(platform, {"close": f"Mod+{key}"})
    assert [r.entry for r in layout.refusals] == ["close"]


def test_a_literal_cmd_chord_is_refused_off_macos() -> None:
    layout = KeyLayout.requested(Platform.OTHER, {"close": "Cmd+Q"})
    assert [r.entry for r in layout.refusals] == ["close"]


def test_a_literal_cmd_chord_binds_on_macos() -> None:
    layout = KeyLayout.requested(Platform.MAC, {"close": "Cmd+Q"})
    assert layout.chords[KeyAction.CLOSE] == Chord.lux("Q")
    assert layout.refusals == ()


def test_ctrl_shift_is_the_lux_modifier_off_macos() -> None:
    layout = KeyLayout.requested(Platform.OTHER, {"toggle-float": "Ctrl+Shift+Y"})
    assert layout.chords[KeyAction.TOGGLE_FLOAT] == Chord.lux("Y")
    assert layout.refusals == ()


def test_ctrl_shift_taken_by_a_default_is_refused_as_that_chord() -> None:
    layout = KeyLayout.requested(Platform.OTHER, {"toggle-float": "Ctrl+Shift+W"})
    assert layout.chords[KeyAction.TOGGLE_FLOAT] == Chord.lux("T")
    assert [r.entry for r in layout.refusals] == ["toggle-float"]
    assert "close" in layout.refusals[0].reason


def test_ctrl_shift_is_no_chord_of_the_display_on_macos() -> None:
    layout = KeyLayout.requested(Platform.MAC, {"close": "Ctrl+Shift+Q"})
    assert [r.entry for r in layout.refusals] == ["close"]
    assert layout.chords[KeyAction.CLOSE] == Chord.lux("W")


@pytest.mark.parametrize(
    "text",
    ["Return", "Shift+Return", "Ctrl+C", "Ctrl+V", "Ctrl+Q", "Alt+Q", "Ctrl+Alt+Q"],
)
def test_a_chord_without_the_lux_modifier_is_refused(text: str) -> None:
    layout = KeyLayout.requested(Platform.OTHER, {"close": text})
    assert [r.entry for r in layout.refusals] == ["close"]
    assert layout.chords[KeyAction.CLOSE] == Chord.lux("W")
    assert "terminal" in layout.refusals[0].reason


def test_ctrl_shift_c_is_the_terminals_copy() -> None:
    layout = KeyLayout.requested(Platform.OTHER, {"close": "Ctrl+Shift+C"})
    assert [r.entry for r in layout.refusals] == ["close"]


@pytest.mark.parametrize("text", ["Mod+Shift+T", "Mod+Ctrl+T"])
def test_a_chord_asking_for_ctrl_or_shift_beside_mod_is_refused_off_macos(
    text: str,
) -> None:
    layout = KeyLayout.requested(Platform.OTHER, {"toggle-float": text})
    assert [r.entry for r in layout.refusals] == ["toggle-float"]
    assert "Mod already is" in layout.refusals[0].reason
    assert layout.chords[KeyAction.TOGGLE_FLOAT] == Chord.lux("T")


def test_mod_with_shift_binds_on_macos_but_ctrl_does_not() -> None:
    shifted = KeyLayout.requested(Platform.MAC, {"toggle-float": "Mod+Shift+Y"})
    assert shifted.refusals == ()
    ctrled = KeyLayout.requested(Platform.MAC, {"toggle-float": "Mod+Ctrl+Y"})
    assert [r.entry for r in ctrled.refusals] == ["toggle-float"]


def test_mod_with_alt_binds(platform: Platform) -> None:
    layout = KeyLayout.requested(platform, {"toggle-float": "Mod+Alt+T"})
    assert layout.refusals == ()


def test_the_rename_key_taken_by_another_entry_is_refused_by_name(
    platform: Platform,
) -> None:
    layout = KeyLayout.requested(platform, {"toggle-float": "Mod+,"})
    assert [(r.entry, r.reason) for r in layout.refusals] == [
        ("toggle-float", "Mod+, is also bound to rename-terminal")
    ]
    assert layout.chords[KeyAction.RENAME_TERMINAL] == Chord.lux(",")
    assert layout.chords[KeyAction.TOGGLE_FLOAT] == Chord.lux("T")


@pytest.mark.parametrize("key", ["=", "-", ";", ".", "/", "'", "[", "]", "\\", "`"])
def test_a_punctuation_key_binds(platform: Platform, key: str) -> None:
    # name-room holds '.' by default, so it moves out of the way.
    layout = KeyLayout.requested(
        platform, {"name-room": "Mod+U", "toggle-float": f"Mod+{key}"}
    )
    assert layout.refusals == ()
    assert layout.chords[KeyAction.TOGGLE_FLOAT] == Chord.lux(key)


@pytest.mark.parametrize("key", ["é", "~", "@", "ß"])
def test_a_character_with_no_imgui_key_is_refused(platform: Platform, key: str) -> None:
    layout = KeyLayout.requested(platform, {"toggle-float": f"Mod+{key}"})
    assert [r.entry for r in layout.refusals] == ["toggle-float"]
    assert "unknown key" in layout.refusals[0].reason
