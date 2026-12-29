"""Option is Alt on the layouts Ghostty chose, and only there."""

from __future__ import annotations

import pytest
from imgui_bundle import imgui

from punt_lux.display.keys.option_key import OptionKey
from punt_lux.display.terminal.keymap import ALT, CTRL, SHIFT, SUPER


@pytest.mark.parametrize(
    "layout,is_alt",
    [
        ("com.apple.keylayout.US", True),
        ("com.apple.keylayout.USInternational", True),
        ("com.apple.keylayout.USInternational-PC", False),
        ("com.apple.keylayout.ABC", False),
        ("com.apple.keylayout.British", False),
        ("com.apple.inputmethod.Kotoeri.RomajiTyping.Japanese", False),
        ("", False),
    ],
)
def test_option_is_alt_by_layout(layout: str, is_alt: bool) -> None:
    option = OptionKey()
    option.strike(layout)
    assert option.is_alt_chord(ALT | SHIFT) is is_alt
    assert option.spent_typing(ALT | SHIFT) == (ALT if layout and not is_alt else 0)


@pytest.mark.parametrize("layout", ["US", "German"])
@pytest.mark.parametrize("mods", [0, SHIFT, ALT | CTRL, ALT | SUPER])
def test_the_layout_decides_bare_option_chords_only(layout: str, mods: int) -> None:
    option = OptionKey()
    option.strike(f"com.apple.keylayout.{layout}")
    assert (option.is_alt_chord(mods), option.spent_typing(mods)) == (False, 0)


def test_no_layout_is_known_before_the_first_chord() -> None:
    assert not OptionKey().is_alt_chord(ALT)


def test_a_second_terminal_out_of_reach_changes_nothing() -> None:
    created = imgui.create_context()
    option = OptionKey()
    option.strike("com.apple.keylayout.US")
    option.note_terminal(takes_next_key=True)
    option.note_terminal(takes_next_key=False)
    assert option.is_alt_in_terminal
    imgui.destroy_context(created)
