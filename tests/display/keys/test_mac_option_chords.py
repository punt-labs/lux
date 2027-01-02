"""Where Option is Alt, a terminal gets the plain key press instead of a character."""

from __future__ import annotations

import logging
import platform
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any, NamedTuple
from unittest.mock import MagicMock, patch

import pytest
from imgui_bundle import imgui

from punt_lux.display.keys.mac_option_chords import MacOptionChords
from punt_lux.display.keys.option_key import OptionKey

US = "com.apple.keylayout.US"
US_INTERNATIONAL = "com.apple.keylayout.USInternational"
GERMAN = "com.apple.keylayout.German"
SHIFT, CONTROL, OPTION, COMMAND = 1 << 17, 1 << 18, 1 << 19, 1 << 20
B, E, GRAVE = 11, 14, 50
PLAIN = {B: "b", E: "e", GRAVE: "`"}


_BUILD = (
    "keyEventWithType_location_modifierFlags_timestamp_windowNumber_context_"
    "characters_charactersIgnoringModifiers_isARepeat_keyCode_"
)


class _Built(NamedTuple):
    """A key press, in the order AppKit takes its parts."""

    kind: object
    location: object
    flags: int
    timestamp: object
    window: object
    context: object
    characters: str
    unmodified: object
    is_repeat: bool
    key: int


def _appkit() -> Any:
    """Return the AppKit names Lux uses; key presses are built as plain records."""
    events = MagicMock()
    events.configure_mock(**{_BUILD: _Built})
    return SimpleNamespace(
        NSEvent=events,
        NSEventMaskKeyDown=1 << 10,
        NSEventModifierFlagOption=OPTION,
        NSEventModifierFlagControl=CONTROL,
        NSEventModifierFlagCommand=COMMAND,
    )


def _press(key: int, flags: int, layout: str, *, repeat: bool = False) -> Any:
    event = MagicMock()
    event.modifierFlags.return_value = flags
    event.keyCode.return_value = key
    event.isARepeat.return_value = repeat

    def characters(held: int) -> str:
        if held & OPTION:
            return "∫"
        return PLAIN[key].upper() if held & SHIFT else PLAIN[key]

    event.charactersByApplyingModifiers_.side_effect = characters
    context = event.window.return_value.contentView.return_value.inputContext
    context.return_value.selectedKeyboardInputSource.return_value = layout
    return event


@pytest.fixture
def option() -> Iterator[OptionKey]:
    created = imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(800.0, 600.0)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    imgui.new_frame()
    yield OptionKey()
    imgui.end_frame()
    imgui.destroy_context(created)


@pytest.fixture
def chords(option: OptionKey) -> MacOptionChords:
    option.note_terminal(takes_next_key=True)
    return MacOptionChords(_appkit(), option)


@pytest.mark.parametrize("layout", [US, US_INTERNATIONAL])
@pytest.mark.parametrize("key", [B, E, GRAVE])
def test_a_terminal_gets_the_key_without_option(
    chords: MacOptionChords, layout: str, key: int
) -> None:
    got = chords.rewritten(_press(key, OPTION, layout))
    assert (got.key, got.flags, got.characters) == (key, 0, PLAIN[key])


def test_shift_and_repeat_survive(chords: MacOptionChords) -> None:
    got = chords.rewritten(_press(B, OPTION | SHIFT, US, repeat=True))
    assert (got.flags, got.characters, got.is_repeat) == (SHIFT, "B", True)


@pytest.mark.parametrize(
    "layout",
    [
        GERMAN,
        "com.apple.keylayout.ABC",
        "com.apple.keylayout.USInternational-PC",
        "com.apple.inputmethod.SCIM.ITABC",
        "",
    ],
)
def test_other_layouts_keep_the_press_macos_sent(
    chords: MacOptionChords, layout: str
) -> None:
    event = _press(B, OPTION, layout)
    assert chords.rewritten(event) is event


@pytest.mark.parametrize("flags", [0, SHIFT, OPTION | COMMAND, OPTION | CONTROL])
def test_only_a_bare_option_chord_is_rewritten(
    chords: MacOptionChords, flags: int
) -> None:
    event = _press(B, flags, US)
    assert chords.rewritten(event) is event


def test_a_layout_switch_is_noticed_at_the_next_chord(
    chords: MacOptionChords,
) -> None:
    events = [_press(B, OPTION, layout) for layout in (US, GERMAN, US)]
    kept = [chords.rewritten(event) is event for event in events]
    assert kept == [False, True, False]


def test_a_text_field_still_types_accents(option: OptionKey) -> None:
    event = _press(E, OPTION, US)
    assert MacOptionChords(_appkit(), option).rewritten(event) is event


def test_a_terminal_typing_no_longer_reaches_does_not_count(
    chords: MacOptionChords,
) -> None:
    imgui.end_frame()
    imgui.new_frame()
    event = _press(B, OPTION, US)
    assert chords.rewritten(event) is event


@pytest.mark.parametrize("missing", ["window", "context"])
def test_a_press_for_no_window_of_ours_is_left_alone(
    chords: MacOptionChords, missing: str
) -> None:
    event = _press(B, OPTION, US)
    if missing == "window":
        event.window.return_value = None
    else:
        event.window.return_value.contentView.return_value.inputContext = lambda: None
    assert chords.rewritten(event) is event


def test_watching_starts_on_a_mac_only(monkeypatch: pytest.MonkeyPatch) -> None:
    appkit = _appkit()
    watch = appkit.NSEvent.addLocalMonitorForEventsMatchingMask_handler_
    with patch.dict("sys.modules", {"AppKit": appkit}):
        monkeypatch.setattr(platform, "system", lambda: "Linux")
        MacOptionChords.watch()
        watch.assert_not_called()
        monkeypatch.setattr(platform, "system", lambda: "Darwin")
        MacOptionChords.watch()
    assert watch.call_args.args[0] == 1 << 10


def test_a_mac_without_appkit_says_why(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Darwin")
    with (
        patch.dict("sys.modules", {"AppKit": None}),
        caplog.at_level(logging.WARNING),
    ):
        MacOptionChords.watch()
    assert "Option is not Alt in terminals" in caplog.text
