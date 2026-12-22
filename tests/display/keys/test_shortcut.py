"""Shortcut: parsing a menu item's shortcut string."""

from __future__ import annotations

import pytest

from punt_lux.display.keys.chord import Chord, Modifier, Platform
from punt_lux.display.keys.shortcut import Shortcut


def test_mod_is_the_lux_modifier() -> None:
    assert Shortcut.parse("Mod+Return").chord == Chord.lux("Return")


@pytest.mark.parametrize(
    ("platform", "label"),
    [(Platform.OTHER, "Ctrl+Shift+Return"), (Platform.MAC, "Cmd+Return")],
)
def test_mod_label_per_platform(platform: Platform, label: str) -> None:
    assert Shortcut.parse("Mod+Return").label(platform) == label


def test_mod_binds_everywhere() -> None:
    shortcut = Shortcut.parse("Mod+Return")
    assert shortcut.binds_on(Platform.MAC)
    assert shortcut.binds_on(Platform.OTHER)


def test_literal_cmd_binds_only_on_mac() -> None:
    shortcut = Shortcut.parse("Cmd+Q")
    assert shortcut.binds_on(Platform.MAC)
    assert not shortcut.binds_on(Platform.OTHER)


def test_literal_cmd_keeps_its_text_as_the_label_off_mac() -> None:
    assert Shortcut.parse("Cmd+Q").label(Platform.OTHER) == "Cmd+Q"


def test_literal_ctrl_binds_only_off_mac() -> None:
    assert not Shortcut.parse("Ctrl+Q").binds_on(Platform.MAC)


def test_other_modifiers_parse() -> None:
    chord = Shortcut.parse("Alt+Shift+K").chord
    assert chord.modifiers == {Modifier.ALT, Modifier.SHIFT}


@pytest.mark.parametrize("text", ["", "Mod+", "Hyper+X", "Cmd+Ctrl+Q"])
def test_unreadable_shortcut_raises(text: str) -> None:
    with pytest.raises(ValueError, match="shortcut"):
        Shortcut.parse(text)


@pytest.mark.parametrize(
    ("text", "key"),
    [("Mod+return", "Return"), ("Mod+c", "C"), ("Mod+pageup", "PageUp")],
)
def test_the_key_name_is_canonical(text: str, key: str) -> None:
    assert Shortcut.parse(text).chord.key == key


def test_two_spellings_of_one_chord_are_equal() -> None:
    assert Shortcut.parse("Mod+return").chord == Shortcut.parse("Mod+Return").chord
