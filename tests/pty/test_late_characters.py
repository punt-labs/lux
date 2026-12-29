"""A key that types reaches the program once, however late its character comes."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from typing import Self

import pytest
from imgui_bundle import imgui

from punt_lux.display.keys.option_key import OptionKey
from punt_lux.display.terminal.input import Input
from punt_lux.terminal.ffi import Terminal

US = "com.apple.keylayout.US"
US_INTERNATIONAL = "com.apple.keylayout.USInternational"
ABC = "com.apple.keylayout.ABC"
GERMAN = "com.apple.keylayout.German"
ALT_LAYOUTS = [US, US_INTERNATIONAL]
MAC_ONLY = pytest.mark.skipif(
    sys.platform != "darwin", reason="Alt is always Alt where there is no Option key"
)


class _Keyboard:
    """One terminal's keyboard polled over real ImGui frames."""

    _term: Terminal
    _input: Input
    _sent: list[bytes]

    def __new__(cls, flags: int = 0) -> Self:
        self = super().__new__(cls)
        io = imgui.get_io()
        io.set_ini_filename(None)
        io.display_size = imgui.ImVec2(800.0, 600.0)
        io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
        io.config_input_trickle_event_queue = False
        self._term = Terminal(20, 4)
        if flags:
            self._term.feed(f"\x1b[>{flags}u".encode())
        self._sent = []
        self._input = Input(self._term, self._sent.append)
        self.frame()
        return self

    def close(self) -> None:
        self._input.close()
        self._term.close()

    @property
    def sent(self) -> bytes:
        return b"".join(self._sent)

    def down(self, *keys: imgui.Key) -> None:
        for key in keys:
            imgui.get_io().add_key_event(key, True)

    def up(self, *keys: imgui.Key) -> None:
        for key in keys:
            imgui.get_io().add_key_event(key, False)

    def chars(self, text: str) -> None:
        for char in text:
            imgui.get_io().add_input_character(ord(char))

    def frame(self, count: int = 1, *, polled: bool = True) -> None:
        for _ in range(count):
            imgui.get_io().delta_time = 1 / 60
            imgui.new_frame()
            if polled:
                self._input.poll_keyboard()
            imgui.end_frame()


@pytest.fixture(autouse=True)
def context() -> Iterator[None]:
    created = imgui.create_context()
    yield
    imgui.destroy_context(created)
    OptionKey.shared().strike("")


@pytest.fixture
def plain() -> Iterator[_Keyboard]:
    keyboard = _Keyboard()
    yield keyboard
    keyboard.close()


@pytest.fixture
def kitty() -> Iterator[_Keyboard]:
    """Kitty protocol reporting releases, where a lone key shows as bytes."""
    keyboard = _Keyboard(7)
    yield keyboard
    keyboard.close()


@pytest.mark.parametrize("late", [0, 1, 3])
@pytest.mark.parametrize(
    "flags,expected",
    [(0, b"a"), (1, b"a"), (5, b"a"), (7, b"a\x1b[97;1:3u")],
)
def test_a_letter_arrives_once(late: int, flags: int, expected: bytes) -> None:
    keyboard = _Keyboard(flags)
    keyboard.down(imgui.Key.a)
    keyboard.frame(late)
    keyboard.chars("a")
    keyboard.frame()
    keyboard.up(imgui.Key.a)
    keyboard.frame(2)
    assert keyboard.sent == expected
    keyboard.close()


def test_a_key_released_before_its_character_arrives(kitty: _Keyboard) -> None:
    kitty.down(imgui.Key.a)
    kitty.frame()
    kitty.up(imgui.Key.a)
    kitty.frame(2)
    assert kitty.sent == b""
    kitty.chars("a")
    kitty.frame()
    assert kitty.sent == b"a\x1b[97;1:3u"


def test_two_quick_keys_with_late_characters_stay_in_order(kitty: _Keyboard) -> None:
    kitty.down(imgui.Key.a)
    kitty.frame()
    kitty.down(imgui.Key.b)
    kitty.frame()
    kitty.up(imgui.Key.a, imgui.Key.b)
    kitty.frame()
    kitty.chars("a")
    kitty.frame()
    kitty.chars("b")
    kitty.frame()
    assert kitty.sent == b"ab\x1b[97;1:3u\x1b[98;1:3u"


@pytest.mark.parametrize(
    "key,expected",
    [
        (imgui.Key.enter, b"a\r"),
        (imgui.Key.backspace, b"a\x7f"),
        (imgui.Key.left_arrow, b"a\x1b[D"),
    ],
)
def test_a_key_pressed_while_a_character_is_due_follows_it(
    plain: _Keyboard, key: imgui.Key, expected: bytes
) -> None:
    plain.down(imgui.Key.a)
    plain.frame()
    plain.down(key)
    plain.frame()
    plain.chars("a")
    plain.frame()
    assert plain.sent == expected


@pytest.mark.parametrize(
    "key,expected",
    [
        (imgui.Key.enter, b"\r"),
        (imgui.Key.backspace, b"\x7f"),
        (imgui.Key.up_arrow, b"\x1b[A"),
    ],
)
def test_a_key_that_types_nothing_goes_at_once(
    plain: _Keyboard, key: imgui.Key, expected: bytes
) -> None:
    plain.down(key)
    plain.frame()
    assert plain.sent == expected


def test_a_control_chord_goes_at_once(plain: _Keyboard) -> None:
    plain.down(imgui.Key.mod_ctrl, imgui.Key.c)
    plain.frame()
    assert plain.sent == b"\x03"


@pytest.mark.parametrize("layout", ALT_LAYOUTS)
def test_alt_with_a_letter_and_no_character_goes_at_once(
    plain: _Keyboard, layout: str
) -> None:
    OptionKey.shared().strike(layout)
    plain.down(imgui.Key.mod_alt, imgui.Key.b)
    plain.frame()
    assert plain.sent == b"\x1bb"


@MAC_ONLY
@pytest.mark.parametrize("layout", [ABC, GERMAN])
@pytest.mark.parametrize("flags", [0, 1, 7])
def test_option_with_no_character_sends_nothing_on_other_layouts(
    layout: str, flags: int
) -> None:
    OptionKey.shared().strike(layout)
    keyboard = _Keyboard(flags)
    keyboard.down(imgui.Key.mod_alt, imgui.Key.u)  # starts an umlaut
    keyboard.frame(60)  # held until ImGui repeats it
    keyboard.up(imgui.Key.u)
    keyboard.frame(3)
    assert keyboard.sent == b""
    keyboard.close()


@pytest.mark.parametrize("layout", [ABC, GERMAN])
@pytest.mark.parametrize(
    "flags,expected",
    [(0, "é"), (1, "é"), (7, "é\x1b[233::101;1:3u")],
)
def test_an_accent_key_and_its_letter_send_the_accented_letter(
    layout: str, flags: int, expected: str
) -> None:
    OptionKey.shared().strike(layout)
    keyboard = _Keyboard(flags)
    keyboard.down(imgui.Key.mod_alt, imgui.Key.e)
    keyboard.frame(3)
    keyboard.up(imgui.Key.e, imgui.Key.mod_alt)
    keyboard.frame(3)
    keyboard.down(imgui.Key.e)
    keyboard.chars("é")
    keyboard.frame(3)
    keyboard.up(imgui.Key.e)
    keyboard.frame(3)
    assert keyboard.sent.decode() == expected
    keyboard.close()


@pytest.mark.parametrize("late", [1, 3])
@pytest.mark.parametrize("flags", [0, 1, 7])
def test_a_late_option_character_arrives_once(late: int, flags: int) -> None:
    OptionKey.shared().strike(GERMAN)
    keyboard = _Keyboard(flags)
    keyboard.down(imgui.Key.mod_alt, imgui.Key.l)
    keyboard.frame(late)
    keyboard.chars("@")
    keyboard.frame()
    keyboard.up(imgui.Key.mod_alt, imgui.Key.l)
    keyboard.frame(3)
    assert keyboard.sent == b"@"
    keyboard.close()


@pytest.mark.parametrize("layout", ALT_LAYOUTS)
@pytest.mark.parametrize(
    "keys,char,flags,expected",
    [
        ((imgui.Key.b,), "b", 0, b"\x1bb"),
        ((imgui.Key.b,), "b", 1, b"\x1b[98;3u"),
        ((imgui.Key.mod_shift, imgui.Key.b), "B", 0, b"\x1bB"),
        ((imgui.Key.mod_shift, imgui.Key.b), "B", 1, b"\x1b[98;4u"),
        ((imgui.Key.mod_shift, imgui.Key.slash), "?", 0, b"\x1b?"),
        ((imgui.Key.mod_shift, imgui.Key.slash), "?", 1, b"\x1b[47;4u"),
        ((imgui.Key.grave_accent,), "`", 0, b"\x1b`"),
        ((imgui.Key.grave_accent,), "`", 1, b"\x1b[96;3u"),
        ((imgui.Key.b,), "b", 7, b"\x1b[98;3u\x1b[98;1:3u"),
        ((imgui.Key.space,), " ", 0, b"\x1b "),
        ((imgui.Key.space,), " ", 1, b"\x1b[32;3u"),
        ((imgui.Key.space,), " ", 7, b"\x1b[32;3u\x1b[32;1:3u"),
        ((imgui.Key.keypad5,), "5", 0, b"\x1b5"),
        ((imgui.Key.keypad5,), "5", 1, b"\x1b[53;3u"),
        ((imgui.Key.keypad5,), "5", 7, b"\x1b[53;3u"),
    ],
)
def test_option_with_its_plain_character_is_one_alt_chord(
    layout: str, keys: tuple[imgui.Key, ...], char: str, flags: int, expected: bytes
) -> None:
    OptionKey.shared().strike(layout)
    keyboard = _Keyboard(flags)
    keyboard.down(imgui.Key.mod_alt, *keys)
    keyboard.chars(char)
    keyboard.frame()
    keyboard.up(imgui.Key.mod_alt, *keys)
    keyboard.frame(3)
    assert keyboard.sent == expected
    keyboard.close()


@pytest.mark.skipif(sys.platform == "darwin", reason="a Mac always names its layout")
@pytest.mark.parametrize("flags,expected", [(0, b"\x1ba"), (1, b"\x1b[97;3u")])
def test_alt_with_text_is_a_chord_where_there_is_no_layout(
    flags: int, expected: bytes
) -> None:
    keyboard = _Keyboard(flags)
    keyboard.down(imgui.Key.mod_alt, imgui.Key.a)
    keyboard.chars("a")
    keyboard.frame(3)
    assert keyboard.sent == expected
    keyboard.close()


@pytest.mark.parametrize(
    "flags,expected",
    [(0, b"@"), (1, b"@"), (5, b"@"), (7, b"@\x1b[64::108;1:3u")],
)
@pytest.mark.parametrize("option_first", [True, False])
def test_a_character_typed_with_option_is_no_alt_chord(
    flags: int, expected: bytes, option_first: bool
) -> None:
    OptionKey.shared().strike(GERMAN)
    keyboard = _Keyboard(flags)
    keyboard.down(imgui.Key.mod_alt, imgui.Key.l)
    keyboard.chars("@")
    keyboard.frame()
    lifted = [imgui.Key.mod_alt, imgui.Key.l]
    for key in lifted if option_first else reversed(lifted):
        keyboard.up(key)
        keyboard.frame(2)
    assert keyboard.sent == expected
    keyboard.close()


def test_option_pressed_after_a_letter_shows_in_its_release(kitty: _Keyboard) -> None:
    OptionKey.shared().strike(GERMAN)
    kitty.down(imgui.Key.l)
    kitty.chars("l")
    kitty.frame()
    kitty.down(imgui.Key.mod_alt)
    kitty.frame()
    kitty.up(imgui.Key.l)
    kitty.frame()
    assert kitty.sent == b"l\x1b[108;3:3u"


@pytest.mark.parametrize("layout", [*ALT_LAYOUTS, GERMAN])
@pytest.mark.parametrize(
    "flags,keys,expected",
    [
        (0, (imgui.Key.left_arrow,), b"\x1b[1;3D"),
        (0, (imgui.Key.backspace,), b"\x1b\x7f"),
        (0, (imgui.Key.mod_ctrl, imgui.Key.a), b"\x1b\x01"),
        (0, (imgui.Key.mod_ctrl, imgui.Key.left_bracket), b""),
        (0, (imgui.Key.mod_ctrl, imgui.Key.mod_shift, imgui.Key.a), b""),
        (0, (imgui.Key.mod_super, imgui.Key.t), b""),
        (1, (imgui.Key.left_arrow,), b"\x1b[1;3D"),
        (1, (imgui.Key.backspace,), b"\x1b[127;3u"),
        (1, (imgui.Key.mod_ctrl, imgui.Key.a), b"\x1b[97;7u"),
    ],
)
@MAC_ONLY
def test_other_option_chords_are_the_same_on_every_layout(
    layout: str, flags: int, keys: tuple[imgui.Key, ...], expected: bytes
) -> None:
    OptionKey.shared().strike(layout)
    keyboard = _Keyboard(flags)
    keyboard.down(imgui.Key.mod_alt, *keys)
    keyboard.frame(3)
    assert keyboard.sent == expected
    keyboard.close()


@pytest.mark.parametrize("layout", ALT_LAYOUTS)
def test_option_released_before_its_letter_leaves_no_key_down(
    kitty: _Keyboard, layout: str
) -> None:
    OptionKey.shared().strike(layout)
    kitty.down(imgui.Key.mod_alt, imgui.Key.b)
    kitty.chars("b")
    kitty.frame()
    kitty.up(imgui.Key.mod_alt)
    kitty.frame(2)
    kitty.up(imgui.Key.b)
    kitty.frame(60)
    assert kitty.sent == b"\x1b[98;3u\x1b[98;1:3u"


def test_alt_with_a_character_sends_it_once(kitty: _Keyboard) -> None:
    kitty.down(imgui.Key.mod_alt, imgui.Key.a)
    kitty.chars("å")
    kitty.frame(3)
    assert kitty.sent.count(b"\x1b[") == 1


def test_a_held_key_sends_no_lone_repeat(kitty: _Keyboard) -> None:
    kitty.down(imgui.Key.a)
    kitty.chars("a")
    kitty.frame(40)  # past ImGui's repeat delay, with no system repeat yet
    assert kitty.sent == b"a"
    kitty.chars("a")
    kitty.frame(10)
    assert b"97u" not in kitty.sent
    assert kitty.sent.count(b"a") + kitty.sent.count(b"97;1:2") == 2


@pytest.mark.parametrize(
    "modifier,key,once",
    [
        (imgui.Key.mod_ctrl, imgui.Key.a, b"\x01"),
        (imgui.Key.mod_alt, imgui.Key.b, b"\x1bb"),
    ],
)
def test_a_held_chord_still_repeats(
    plain: _Keyboard, modifier: imgui.Key, key: imgui.Key, once: bytes
) -> None:
    OptionKey.shared().strike(US)
    plain.down(modifier, key)
    plain.frame(40)
    assert plain.sent.startswith(once * 2)


def test_a_dead_key_sends_nothing_of_its_own(kitty: _Keyboard) -> None:
    kitty.down(imgui.Key.apostrophe)
    kitty.frame()
    kitty.up(imgui.Key.apostrophe)
    kitty.down(imgui.Key.e)
    kitty.frame()
    kitty.chars("é")
    kitty.frame()
    kitty.up(imgui.Key.e)
    kitty.frame()
    # the release names the key too, as the alternate-keys flag asks
    assert kitty.sent == "é\x1b[233::101;1:3u".encode()


def test_a_key_that_never_types_does_not_hold_the_next_one(plain: _Keyboard) -> None:
    plain.down(imgui.Key.apostrophe)
    plain.frame()
    plain.down(imgui.Key.enter)
    plain.frame()
    plain.up(imgui.Key.enter)
    plain.frame(60)
    assert plain.sent == b"\r"


@pytest.mark.parametrize("text", ["é", "ß", "你好"])
def test_text_with_no_key_of_its_own_arrives(kitty: _Keyboard, text: str) -> None:
    kitty.chars(text)
    kitty.frame(3)
    assert kitty.sent == text.encode()


def test_a_character_due_when_focus_left_is_not_waited_for(kitty: _Keyboard) -> None:
    kitty.down(imgui.Key.a)
    kitty.frame()
    kitty.frame(3, polled=False)
    kitty.up(imgui.Key.a)
    kitty.down(imgui.Key.enter)
    kitty.frame()
    assert kitty.sent == b"\r"


@pytest.mark.parametrize("flags", [0, 5, 7])
def test_a_slow_queue_of_characters_loses_no_order(flags: int) -> None:
    keyboard = _Keyboard(flags)
    text = "abcdefghijklmnopqrst"
    keys = [getattr(imgui.Key, char) for char in text]
    due = list(text)
    for tick in range(4 * len(text)):
        if tick < 2 * len(keys):
            (keyboard.up if tick % 2 else keyboard.down)(keys[tick // 2])
        elif tick == 2 * len(keys):
            keyboard.down(imgui.Key.backspace)
        elif tick == 2 * len(keys) + 1:
            keyboard.up(imgui.Key.backspace)
        elif tick == 2 * len(keys) + 2:
            keyboard.down(imgui.Key.enter)
        elif tick == 2 * len(keys) + 3:
            keyboard.up(imgui.Key.enter)
        if tick % 4 == 3:
            keyboard.chars(due.pop(0))
        keyboard.frame()
    letters = "".join(f"{c}\x1b[{ord(c)};1:3u" for c in text) if flags == 7 else text
    assert keyboard.sent == letters.encode() + b"\x7f\r"
    keyboard.close()


def test_a_dead_key_holds_enter_for_half_a_second_of_silence(
    plain: _Keyboard,
) -> None:
    plain.down(imgui.Key.apostrophe)
    plain.frame()
    plain.down(imgui.Key.enter)
    plain.frame()
    plain.up(imgui.Key.enter)
    plain.frame(20)
    assert plain.sent == b""
    plain.frame(15)
    assert plain.sent == b"\r"


@pytest.mark.parametrize(
    "key,expected",
    [
        (imgui.Key.enter, b"a\r"),
        (imgui.Key.backspace, b"a\x7f"),
        (imgui.Key.tab, b"a\t"),
        (imgui.Key.left_arrow, b"a\x1b[D"),
    ],
)
def test_a_letter_leads_a_key_that_went_down_in_its_frame(
    plain: _Keyboard, key: imgui.Key, expected: bytes
) -> None:
    plain.down(imgui.Key.a, key)
    plain.frame()
    plain.up(imgui.Key.a, key)
    plain.frame(2)
    plain.chars("a")
    plain.frame()
    assert plain.sent == expected


def test_an_earlier_letter_released_as_enter_goes_down(kitty: _Keyboard) -> None:
    kitty.down(imgui.Key.a)
    kitty.chars("a")
    kitty.frame()
    kitty.up(imgui.Key.a)
    kitty.down(imgui.Key.enter)
    kitty.frame()
    assert kitty.sent == b"a\x1b[97;1:3u\r"


@pytest.mark.parametrize("flags", [0, 7])
def test_two_letters_of_one_frame_keep_the_order_of_their_characters(
    flags: int,
) -> None:
    keyboard = _Keyboard(flags)
    keyboard.down(imgui.Key.b, imgui.Key.a)
    keyboard.frame()
    keyboard.down(imgui.Key.enter)
    keyboard.frame()
    keyboard.chars("ba")
    keyboard.frame()
    keyboard.up(imgui.Key.b, imgui.Key.a, imgui.Key.enter)
    keyboard.frame(2)
    if flags:
        assert keyboard.sent == b"ba\r\x1b[97;1:3u\x1b[98;1:3u"
    else:
        assert keyboard.sent == b"ba\r"
    keyboard.close()


@pytest.mark.parametrize("polled", [True, False])
def test_a_key_released_unseen_does_not_change_later_typing(
    plain: _Keyboard, polled: bool
) -> None:
    plain.down(imgui.Key.n)
    plain.chars("т")
    plain.frame()
    if polled:  # the window loses focus with the key down
        imgui.get_io().add_focus_event(False)
        plain.frame()
        imgui.get_io().add_focus_event(True)
    else:
        plain.frame(polled=False)
        plain.up(imgui.Key.n)
        plain.frame(3, polled=False)
    plain.frame(3)
    for key, char in zip((imgui.Key.n, imgui.Key.j, imgui.Key.n), "тот", strict=True):
        plain.down(key)
        plain.frame()
        plain.chars(char)
        plain.frame()
        plain.up(key)
        plain.frame()
    assert plain.sent == "ттот".encode()


def test_a_repeated_letter_with_very_late_characters_keeps_its_place(
    plain: _Keyboard,
) -> None:
    plain.down(imgui.Key.n)
    plain.frame()
    plain.down(imgui.Key.j)
    plain.frame()
    plain.up(imgui.Key.n)
    plain.frame()
    plain.up(imgui.Key.j)
    plain.down(imgui.Key.n)
    plain.frame()
    plain.up(imgui.Key.n)
    plain.down(imgui.Key.enter)
    plain.frame()
    plain.up(imgui.Key.enter)
    plain.frame(10)
    plain.chars("т")
    plain.frame()
    plain.chars("от")
    plain.frame(60)
    assert plain.sent == "тот\r".encode()
