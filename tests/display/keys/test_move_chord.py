"""Move to Room is Alt+Shift+number where the Lux modifier is Ctrl+Shift."""

from __future__ import annotations

import pytest

from punt_lux.display.keys.chord import Chord, Modifier, Platform
from punt_lux.display.keys.key_layout import KeyLayout
from punt_lux.display.tiling.tile_action import MoveToRoom, SwitchRoom

_ALT_SHIFT = frozenset({Modifier.ALT, Modifier.SHIFT})


def _shown(layout: KeyLayout) -> dict[str, str]:
    return {e.label: e.chord for g in layout.listing() for e in g.entries}


@pytest.mark.parametrize(
    ("platform", "keys"),
    [(Platform.OTHER, "Alt+Shift+1 … 0"), (Platform.MAC, "Cmd+Alt+1 … 0")],
)
def test_the_ten_move_keys_are_one_line(platform: Platform, keys: str) -> None:
    assert _shown(KeyLayout.defaults(platform))["Move to Room"] == keys


def test_alt_shift_moves_and_ctrl_shift_goes() -> None:
    keymap = KeyLayout.defaults(Platform.OTHER).keymap()
    assert keymap.resolve(Chord("3", _ALT_SHIFT)) == MoveToRoom(3)
    assert keymap.resolve(Chord.lux("3")) == SwitchRoom(3)


@pytest.mark.parametrize("text", ["Mod+Alt+3", "Ctrl+Shift+Alt+3"])
def test_a_file_in_the_earlier_form_still_wins(text: str) -> None:
    layout = KeyLayout.requested(Platform.OTHER, {"to-room-3": text})
    assert not layout.refusals
    moved = Chord("3", frozenset({Modifier.LUX, Modifier.ALT}))
    assert layout.keymap().resolve(moved) == MoveToRoom(3)


def test_a_file_can_spell_alt_shift_and_a_digit() -> None:
    entries = {"to-room-1": "Alt+Shift+2", "to-room-2": "Alt+Shift+1"}
    layout = KeyLayout.requested(Platform.OTHER, entries)
    assert not layout.refusals
    assert layout.keymap().resolve(Chord("2", _ALT_SHIFT)) == MoveToRoom(1)


@pytest.mark.parametrize(
    ("platform", "text"),
    [(Platform.OTHER, "Alt+Shift+B"), (Platform.MAC, "Alt+Shift+3")],
)
def test_alt_shift_is_otherwise_the_terminals(platform: Platform, text: str) -> None:
    assert KeyLayout.requested(platform, {"to-room-3": text}).refusals
