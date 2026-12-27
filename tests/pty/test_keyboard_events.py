"""Presses, repeats, releases and IME text cross the same encoder boundary."""

from __future__ import annotations

from collections.abc import Iterator
from unittest.mock import Mock

import pytest
from imgui_bundle import imgui

from punt_lux.display.terminal.input import Input
from punt_lux.display.terminal.input_events import KeyboardEvents, lib
from punt_lux.display.terminal.keymap import KEYMAP
from punt_lux.terminal.ffi import Terminal


@pytest.fixture
def frames() -> Iterator[imgui.IO]:
    context = imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(800.0, 600.0)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    yield io
    imgui.destroy_context(context)


def _poll(keyboard: KeyboardEvents, emit: Mock, count: int = 1) -> None:
    for _ in range(count):
        imgui.get_io().delta_time = 1 / 60
        imgui.new_frame()
        keyboard.poll(emit)
        imgui.end_frame()


def test_poll_emits_all_key_actions_without_text_on_release(frames: imgui.IO) -> None:
    emit = Mock(return_value=True)
    keyboard = KeyboardEvents()
    frames.add_key_event(imgui.Key.enter, True)
    _poll(keyboard, emit, 40)  # past the repeat delay
    frames.add_key_event(imgui.Key.enter, False)
    _poll(keyboard, emit)

    calls = [call.args for call in emit.call_args_list]
    key = KEYMAP[int(imgui.Key.enter)]
    assert calls[0] == (key, 0, None, lib.GHOSTTY_KEY_ACTION_PRESS)
    assert calls[1] == (key, 0, None, lib.GHOSTTY_KEY_ACTION_REPEAT)
    assert calls[-1] == (key, 0, None, lib.GHOSTTY_KEY_ACTION_RELEASE)


def test_empty_key_frame_forwards_ime_text_only_once(frames: imgui.IO) -> None:
    emit = Mock(return_value=True)
    keyboard = KeyboardEvents()
    frames.add_input_character(ord("é"))
    _poll(keyboard, emit, 3)
    emit.assert_called_once_with(
        lib.GHOSTTY_KEY_UNIDENTIFIED, 0, "é", lib.GHOSTTY_KEY_ACTION_PRESS
    )


def test_kitty_event_reporting_receives_release_bytes() -> None:
    term = Terminal(20, 4)
    sent: list[bytes] = []
    encoder = Input(term, sent.append)
    try:
        term.feed(b"\x1b[>3u")
        assert encoder.key(lib.GHOSTTY_KEY_A, 0, "a", lib.GHOSTTY_KEY_ACTION_PRESS)
        sent.clear()
        assert encoder.key(lib.GHOSTTY_KEY_A, 0, None, lib.GHOSTTY_KEY_ACTION_RELEASE)
        assert sent == [b"\x1b[97;1:3u"]
    finally:
        encoder.close()
        term.close()


@pytest.mark.parametrize(
    "key_name,mods,expected",
    [
        ("GHOSTTY_KEY_A", 2, b"\x01"),
        ("GHOSTTY_KEY_E", 2, b"\x05"),
        ("GHOSTTY_KEY_K", 2, b"\x0b"),
        ("GHOSTTY_KEY_U", 2, b"\x15"),
        ("GHOSTTY_KEY_W", 2, b"\x17"),
        ("GHOSTTY_KEY_A", 0, b"a"),
    ],
)
def test_control_chord_without_text_encodes_c0_byte(
    key_name: str, mods: int, expected: bytes
) -> None:
    term = Terminal(20, 4)
    sent: list[bytes] = []
    encoder = Input(term, sent.append)
    text = "a" if expected == b"a" else None
    try:
        key = getattr(lib, key_name)
        assert encoder.key(key, mods, text, lib.GHOSTTY_KEY_ACTION_PRESS)
        assert sent == [expected]
    finally:
        encoder.close()
        term.close()


@pytest.mark.parametrize(
    "key_name,flags,expected",
    [
        ("GHOSTTY_KEY_A", b"\x1b[>1u", b"\x1b[97;5u"),
        ("GHOSTTY_KEY_E", b"\x1b[>1u", b"\x1b[101;5u"),
        ("GHOSTTY_KEY_K", b"\x1b[>3u", b"\x1b[107;5u"),
        ("GHOSTTY_KEY_DIGIT_1", b"\x1b[>1u", b"\x1b[49;5u"),
        # Punctuation chords need the physical-key codepoint too, else the
        # encoder has no key identity: Ctrl-[ (91), Ctrl-\ (92), Ctrl-] (93).
        ("GHOSTTY_KEY_BRACKET_LEFT", b"\x1b[>1u", b"\x1b[91;5u"),
        ("GHOSTTY_KEY_BACKSLASH", b"\x1b[>1u", b"\x1b[92;5u"),
        ("GHOSTTY_KEY_BRACKET_RIGHT", b"\x1b[>1u", b"\x1b[93;5u"),
        ("GHOSTTY_KEY_MINUS", b"\x1b[>1u", b"\x1b[45;5u"),
        ("GHOSTTY_KEY_SEMICOLON", b"\x1b[>1u", b"\x1b[59;5u"),
        ("GHOSTTY_KEY_SLASH", b"\x1b[>1u", b"\x1b[47;5u"),
    ],
)
def test_control_chord_without_text_under_kitty_protocol(
    key_name: str, flags: bytes, expected: bytes
) -> None:
    term = Terminal(20, 4)
    sent: list[bytes] = []
    encoder = Input(term, sent.append)
    try:
        term.feed(flags)
        key = getattr(lib, key_name)
        assert encoder.key(key, 2, None, lib.GHOSTTY_KEY_ACTION_PRESS)
        assert sent == [expected]
    finally:
        encoder.close()
        term.close()


@pytest.mark.parametrize(
    "key_name,flags,press,release",
    [
        ("GHOSTTY_KEY_DIGIT_1", b"", b"1", b""),
        ("GHOSTTY_KEY_DIGIT_1", b"\x1b[>1u", b"1", b""),
        ("GHOSTTY_KEY_DIGIT_1", b"\x1b[>3u", b"1", b"\x1b[49;1:3u"),
        ("GHOSTTY_KEY_DIGIT_1", b"\x1b[>7u", b"1", b"\x1b[49;1:3u"),
        ("GHOSTTY_KEY_DIGIT_1", b"\x1b[>15u", b"\x1b[49u", b"\x1b[49;1:3u"),
        ("GHOSTTY_KEY_DIGIT_3", b"\x1b[>1u", b"3", b""),
        ("GHOSTTY_KEY_DIGIT_3", b"\x1b[>15u", b"\x1b[51u", b"\x1b[51;1:3u"),
    ],
)
def test_a_number_key_sends_what_a_choice_menu_reads(
    key_name: str, flags: bytes, press: bytes, release: bytes
) -> None:
    term = Terminal(20, 4)
    sent: list[bytes] = []
    encoder = Input(term, sent.append)
    text = key_name[-1]
    try:
        term.feed(flags)
        key = getattr(lib, key_name)
        encoder.key(key, 0, text, lib.GHOSTTY_KEY_ACTION_PRESS)
        assert b"".join(sent) == press
        sent.clear()
        encoder.key(key, 0, None, lib.GHOSTTY_KEY_ACTION_RELEASE)
        assert b"".join(sent) == release
    finally:
        encoder.close()
        term.close()


@pytest.mark.parametrize(
    "flags,expected",
    [
        (b"", b"1"),
        (b"\x1b[>1u", b"1"),
        (b"\x1b[>3u", b"1\x1b[49;1:3u"),
        (b"\x1b[>15u", b"\x1b[49u\x1b[49;1:3u"),
    ],
)
def test_a_number_key_tap_reaches_the_program_once_through_imgui(
    flags: bytes, expected: bytes
) -> None:
    context = imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(800.0, 600.0)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    term = Terminal(20, 4)
    sent: list[bytes] = []
    encoder = Input(term, sent.append)
    try:
        term.feed(flags)
        # A window system delivers the key, its character and a quick release
        # in one batch; the digit must arrive as text exactly once.
        io.add_key_event(imgui.Key._1, True)
        io.add_input_character(ord("1"))
        io.add_key_event(imgui.Key._1, False)
        for _ in range(3):
            imgui.new_frame()
            encoder.poll_keyboard()
            imgui.end_frame()
        assert b"".join(sent) == expected
    finally:
        encoder.close()
        term.close()
        imgui.destroy_context(context)
