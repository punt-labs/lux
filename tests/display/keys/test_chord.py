"""Chord: spelling and equality."""

from __future__ import annotations

import pytest

from punt_lux.display.keys.chord import Chord, Modifier, Platform


@pytest.mark.parametrize(
    ("platform", "label"),
    [(Platform.OTHER, "Ctrl+Shift+W"), (Platform.MAC, "Cmd+W")],
)
def test_lux_chord_label_per_platform(platform: Platform, label: str) -> None:
    assert Chord.lux("W").label(platform) == label


def test_plain_modifiers_keep_a_stable_order() -> None:
    chord = Chord("Q", frozenset({Modifier.SHIFT, Modifier.CTRL, Modifier.ALT}))
    assert chord.label(Platform.OTHER) == "Ctrl+Alt+Shift+Q"


def test_modifier_set_distinguishes_chords() -> None:
    assert Chord.lux("W") != Chord("W", frozenset({Modifier.CTRL}))
