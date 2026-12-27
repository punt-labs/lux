"""No key the panel took reaches a terminal, however long it is held.

A terminal reads the keyboard only on frames where the Display claimed nothing,
so these hold a key past the panel's part in it and read the claims.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from imgui_bundle import imgui

from punt_lux.display.keys.key_claims import KeyClaims
from punt_lux.display.terminal.input_events import KeyboardEvents
from punt_lux.display.terminal.keymap import KEYMAP
from tests.display_picker.menus import services
from tests.display_picker.picker_display import PickerDisplay

if TYPE_CHECKING:
    from collections.abc import Iterator


@pytest.fixture
def display(monkeypatch: pytest.MonkeyPatch) -> Iterator[PickerDisplay]:
    picker = PickerDisplay(monkeypatch)
    picker.screen.frames(2)
    picker.menus(services(atlas=()))
    picker.open()
    yield picker
    picker.screen.destroy()


def _read(display: PickerDisplay) -> set[int]:
    """Return the keys a focused terminal would send on the next frame."""
    display.screen.frames(1)
    sent: set[int] = set()

    def emit(key: int, mods: int, text: str | None, action: int) -> bool:
        sent.add(key)
        return True

    if not KeyClaims.shared().any_claimed:  # as the terminal checks first
        KeyboardEvents().poll(emit)
    return sent


def _withheld(display: PickerDisplay, key: imgui.Key = imgui.Key.enter) -> bool:
    display.screen.frames(1)
    claims = KeyClaims.shared()
    return claims.any_claimed or int(key) not in dict(claims.unwithheld(KEYMAP))


def test_a_held_return_is_withheld_while_the_new_terminal_has_focus(
    display: PickerDisplay,
) -> None:
    display.hold(imgui.Key.enter, down=True)
    display.frame_on("atlas.example.com")  # the started terminal takes focus
    display.screen.frames(40)

    assert _withheld(display)
    display.hold(imgui.Key.enter, down=False)
    assert not _withheld(display)


def test_a_held_escape_is_withheld_after_the_panel_has_gone(
    display: PickerDisplay,
) -> None:
    display.hold(imgui.Key.escape, down=True)
    display.screen.frames(40)

    assert not display.is_open
    assert _withheld(display, imgui.Key.escape)
    display.hold(imgui.Key.escape, down=False)
    assert not _withheld(display, imgui.Key.escape)


def test_the_release_frame_of_the_closing_chord_is_withheld(
    display: PickerDisplay,
) -> None:
    display.hold(*display.chord(), down=True)
    for key in display.chord():
        imgui.get_io().add_key_event(key, False)

    assert _withheld(display)
    display.screen.frames(3)
    assert not _withheld(display)


def test_a_terminal_picked_over_the_open_panel_still_gets_keys(
    display: PickerDisplay,
) -> None:
    display.frame_on("atlas.example.com")
    display.screen.click_in("f", dx=20, dy=60)

    display.hold(imgui.Key.a, down=True)

    assert not _withheld(display)


def test_a_refused_chord_is_withheld_for_as_long_as_it_is_held(
    display: PickerDisplay,
) -> None:
    display.press(imgui.Key.escape)
    display.menus([])

    display.hold(*display.chord(), down=True)
    display.screen.frames(40)

    assert not display.is_open
    assert _withheld(display)
    display.hold(*display.chord(), down=False)
    assert not _withheld(display)


@pytest.mark.parametrize("panel_key", ["escape", "enter", "keypad_enter"])
def test_a_letter_typed_while_the_panels_key_is_still_down_arrives(
    display: PickerDisplay, panel_key: str
) -> None:
    key = getattr(imgui.Key, panel_key)
    display.hold(key, down=True)
    display.screen.frames(5)

    # Characters are gone once a frame ends, and a plain letter waits for one.
    imgui.get_io().add_key_event(imgui.Key.mod_alt, True)
    imgui.get_io().add_key_event(imgui.Key.l, True)

    assert _read(display) == {KEYMAP[int(imgui.Key.l)]}
    display.hold(key, down=False)  # the letter is still down
    imgui.get_io().add_key_event(imgui.Key.s, True)
    assert KEYMAP[int(imgui.Key.s)] in _read(display)
