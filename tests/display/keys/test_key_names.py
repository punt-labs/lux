"""KeyNames: every key a chord can name is a real ImGui key."""

from __future__ import annotations

import pytest
from imgui_bundle import imgui

from punt_lux.display.keys.chord import Chord, Modifier
from punt_lux.display.keys.imgui_chords import ImGuiChords
from punt_lux.display.keys.key_names import KeyNames
from punt_lux.display.keys.shortcut import Shortcut

PUNCTUATION = ["=", "-", ";", ",", ".", "/", "'", "[", "]", "\\", "`"]


@pytest.mark.parametrize("key", PUNCTUATION)
def test_a_punctuation_key_parses_in_a_shortcut(key: str) -> None:
    chord = Shortcut.parse(f"Mod+{key}").chord
    assert chord == Chord(key, frozenset({Modifier.LUX}))


@pytest.mark.parametrize("key", PUNCTUATION)
def test_a_punctuation_key_is_a_real_imgui_key(key: str) -> None:
    assert ImGuiChords._imgui_key(key) in imgui.Key.__members__.values()


@pytest.mark.parametrize("name", ["K", "7", "Return", "PageUp", "F12", "Space"])
def test_every_other_key_is_a_real_imgui_key(name: str) -> None:
    assert ImGuiChords._imgui_key(name) is not None


@pytest.mark.parametrize("name", ["é", "~", "Nonsense", ""])
def test_a_name_no_key_has_is_not_a_key(name: str) -> None:
    assert not KeyNames.is_key(name)
    assert ImGuiChords._imgui_key(name) is None
