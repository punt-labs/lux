"""Translate ImGui key and captured pointer frames into Ghostty events."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Self

from imgui_bundle import imgui

from punt_lux.display.keys.key_claims import KeyClaims
from punt_lux.display.keys.option_key import OptionKey
from punt_lux.display.terminal.keymap import KEYMAP, SHIFT, terminal_mods
from punt_lux.display.terminal.typed_keys import TypedKeys
from punt_lux.display.terminal.unshifted_codepoint import UnshiftedCodepoint
from punt_lux.terminal.ffi import Terminal, ffi, handle, init_sized, lib as lib

if TYPE_CHECKING:
    from pyghostty._ffi import GhosttyKeyEncoderImpl, GhosttyMouseEncoderImpl, Pointer

    from punt_lux.display.terminal.input import MouseFrame

_MOUSE_BUTTONS = (
    (imgui.MouseButton_.left, lib.GHOSTTY_MOUSE_BUTTON_LEFT),
    (imgui.MouseButton_.right, lib.GHOSTTY_MOUSE_BUTTON_RIGHT),
    (imgui.MouseButton_.middle, lib.GHOSTTY_MOUSE_BUTTON_MIDDLE),
)


class KeyboardEvents:
    """Read one terminal's ImGui keyboard frames into Ghostty key strokes."""

    _typed_keys: TypedKeys
    _frame: int

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._typed_keys = TypedKeys()
        self._frame = 0
        return self

    @staticmethod
    def modifiers() -> int:
        return terminal_mods()

    @staticmethod
    def consumed(mods: int, text: str | None) -> int:
        return mods & SHIFT if text else 0

    def poll(self, emit: Callable[[int, int, str | None, int], bool]) -> bool:
        """Send what this frame completed. True if bytes were sent."""
        mods, now = terminal_mods(), imgui.get_time()
        frame = imgui.get_frame_count()
        if frame != self._frame + 1:  # unfocused or claimed in between
            self._typed_keys.forget_due()
        self._frame = frame
        self._keys(mods, now)
        self._typed_keys.forget_lifted(
            {key for held, key in KEYMAP.items() if imgui.is_key_down(imgui.Key(held))}
        )
        self._characters(mods, now)
        return self._typed_keys.send(now, emit)

    @property
    def has_unsent(self) -> bool:
        """Return whether a key read has yet to be sent."""
        return self._typed_keys.has_unsent

    def leave(self, emit: Callable[[int, int, str | None, int], bool]) -> bool:
        """Send what needs no more reading. True if bytes were sent."""
        return self._typed_keys.flush(emit)

    def _keys(self, mods: int, now: float) -> None:
        # Keys that go down in one frame carry no order of their own. Those that
        # type lead, so Enter cannot pass the letter struck with it.
        for imgui_key, ghostty_key in sorted(
            KeyClaims.shared().unwithheld(KEYMAP),
            key=lambda entry: not TypedKeys.types(entry[1]),
        ):
            key = imgui.Key(imgui_key)
            if imgui.is_key_pressed(key, repeat=True):
                if imgui.is_key_pressed(key, repeat=False):
                    self._typed_keys.press(ghostty_key, mods, now)
                else:
                    self._typed_keys.repeat(ghostty_key, mods)
            if imgui.is_key_released(key):
                self._typed_keys.release(ghostty_key, mods)

    def _characters(self, mods: int, now: float) -> None:
        """Hand each character to its key, or queue it as typed on its own.

        With only withheld keys down, a character no key awaits is the system
        repeating a withheld one.
        """
        claims = KeyClaims.shared()
        is_typing = not claims.is_withholding or any(
            imgui.is_key_down(imgui.Key(key)) for key, _ in claims.unwithheld(KEYMAP)
        )
        for code in imgui.get_io().input_queue_characters:
            if code < 0x20 or code == 0x7F:
                continue
            char = chr(code)
            if not self._typed_keys.claim(char, now) and is_typing:
                self._typed_keys.type(char, mods)


class KeyEncoding:
    _typed: dict[int, tuple[str, int]]
    _encoder: Pointer[Pointer[GhosttyKeyEncoderImpl]]

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._typed = {}
        self._encoder = ffi.new("GhosttyKeyEncoder*")
        lib.ghostty_key_encoder_new(ffi.NULL, self._encoder)
        return self

    def close(self) -> None:
        self._typed.clear()
        lib.ghostty_key_encoder_free(self._encoder[0])

    def encode(
        self,
        term: Terminal,
        stroke: tuple[int, int, str | None, int],
        out: Pointer[bytes],
        out_len: Pointer[int],
    ) -> int:
        key, mods, text, action = stroke
        unshifted, mods = self._name(stroke)
        if action == lib.GHOSTTY_KEY_ACTION_RELEASE:
            text = None
        event = ffi.new("GhosttyKeyEvent*")
        lib.ghostty_key_event_new(ffi.NULL, event)
        try:
            ev = event[0]
            lib.ghostty_key_event_set_action(ev, action)
            lib.ghostty_key_event_set_key(ev, key)
            lib.ghostty_key_event_set_mods(ev, mods)
            lib.ghostty_key_event_set_consumed_mods(
                ev, KeyboardEvents.consumed(mods, text)
            )
            if text:
                data = text.encode()
                lib.ghostty_key_event_set_utf8(ev, data, len(data))
            if codepoint := UnshiftedCodepoint.of(key, unshifted):
                lib.ghostty_key_event_set_unshifted_codepoint(ev, codepoint)
            lib.ghostty_key_encoder_setopt_from_terminal(self._encoder[0], handle(term))
            # Set last: reading the terminal's modes puts this one back to false.
            is_alt = OptionKey.shared().is_alt_chord(mods)
            option = ffi.new("int*", int(is_alt))
            lib.ghostty_key_encoder_setopt(
                self._encoder[0],
                lib.GHOSTTY_KEY_ENCODER_OPT_MACOS_OPTION_AS_ALT,
                option,
            )
            return lib.ghostty_key_encoder_encode(
                self._encoder[0], ev, out, len(out), out_len
            )
        finally:
            lib.ghostty_key_event_free(event[0])

    def _name(self, stroke: tuple[int, int, str | None, int]) -> tuple[str, int]:
        """Return the character that names the key, and the modifiers still held.

        The character is "" when the key alone names it. A release carries no
        text, so it is named by what its press typed, and an Option that went
        into typing it is no part of the chord then either.
        """
        key, mods, text, action = stroke
        if action == lib.GHOSTTY_KEY_ACTION_RELEASE:
            typed, spent = self._typed.pop(key, ("", 0))
            return typed, mods & ~spent
        option = OptionKey.shared()
        # Alt+Shift+/ is not Alt+?. Space and keypad digits have only their text.
        is_named = option.is_alt_chord(mods) and UnshiftedCodepoint.of(key, "")
        if not text or is_named:
            return "", mods
        spent = option.spent_typing(mods)
        self._typed[key] = (text, spent)
        return text, mods & ~spent


class MouseEvents:
    _encoder: Pointer[Pointer[GhosttyMouseEncoderImpl]]
    _buttons_down: int
    _last_cell: tuple[bool, int, int] | None

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._encoder = ffi.new("GhosttyMouseEncoder*")
        lib.ghostty_mouse_encoder_new(ffi.NULL, self._encoder)
        self._buttons_down = 0
        self._last_cell = None
        return self

    @property
    def captured(self) -> bool:
        return bool(self._buttons_down)

    def close(self) -> None:
        lib.ghostty_mouse_encoder_free(self._encoder[0])

    def poll(
        self,
        frame: MouseFrame,
        term: Terminal,
        out: Pointer[bytes],
        out_len: Pointer[int],
        emit: Callable[[int], bool],
    ) -> None:
        self._buttons(frame, term, out, out_len, emit)
        pixels = term.mode(1016)
        cell = (pixels, *frame.program_position(pixels=pixels))
        if cell != self._last_cell:
            self._last_cell = cell
            held = self._held_button()
            emit(
                self._encode(
                    lib.GHOSTTY_MOUSE_ACTION_MOTION, held, frame, term, out, out_len
                )
            )
        if frame.hovered and (wheel := imgui.get_io().mouse_wheel):
            button = (
                lib.GHOSTTY_MOUSE_BUTTON_FOUR
                if wheel > 0
                else lib.GHOSTTY_MOUSE_BUTTON_FIVE
            )
            for _ in range(min(5, max(1, int(abs(wheel))))):
                emit(
                    self._encode(
                        lib.GHOSTTY_MOUSE_ACTION_PRESS,
                        button,
                        frame,
                        term,
                        out,
                        out_len,
                    )
                )

    def _held_button(self) -> int:
        return next((b for _, b in _MOUSE_BUTTONS if self._buttons_down & (1 << b)), 0)

    def _buttons(
        self,
        frame: MouseFrame,
        term: Terminal,
        out: Pointer[bytes],
        out_len: Pointer[int],
        emit: Callable[[int], bool],
    ) -> None:
        for imgui_button, button in _MOUSE_BUTTONS:
            if frame.hovered and imgui.is_mouse_clicked(imgui_button):
                self._buttons_down |= 1 << button
                emit(
                    self._encode(
                        lib.GHOSTTY_MOUSE_ACTION_PRESS,
                        button,
                        frame,
                        term,
                        out,
                        out_len,
                    )
                )
            if self._buttons_down & (1 << button) and imgui.is_mouse_released(
                imgui_button
            ):
                self._buttons_down &= ~(1 << button)
                emit(
                    self._encode(
                        lib.GHOSTTY_MOUSE_ACTION_RELEASE,
                        button,
                        frame,
                        term,
                        out,
                        out_len,
                    )
                )

    def _encode(
        self,
        action: int,
        button: int,
        frame: MouseFrame,
        term: Terminal,
        out: Pointer[bytes],
        out_len: Pointer[int],
    ) -> int:
        event = ffi.new("GhosttyMouseEvent*")
        lib.ghostty_mouse_event_new(ffi.NULL, event)
        try:
            ev = event[0]
            lib.ghostty_mouse_event_set_action(ev, action)
            if button:
                lib.ghostty_mouse_event_set_button(ev, button)
            lib.ghostty_mouse_event_set_mods(ev, KeyboardEvents.modifiers())
            pos = ffi.new("GhosttyMousePosition*")
            width, height = Terminal.CELL_PIXELS
            pos.x, pos.y = frame.program_position(pixels=term.mode(1016))
            lib.ghostty_mouse_event_set_position(ev, pos[0])
            encoder = self._encoder[0]
            lib.ghostty_mouse_encoder_setopt_from_terminal(encoder, handle(term))
            size = init_sized("GhosttyMouseEncoderSize")
            size.screen_width = frame.cols * width
            size.screen_height = frame.rows * height
            size.cell_width, size.cell_height = width, height
            lib.ghostty_mouse_encoder_setopt(
                encoder, lib.GHOSTTY_MOUSE_ENCODER_OPT_SIZE, size
            )
            pressed = ffi.new("bool*", self._buttons_down != 0)
            lib.ghostty_mouse_encoder_setopt(
                encoder, lib.GHOSTTY_MOUSE_ENCODER_OPT_ANY_BUTTON_PRESSED, pressed
            )
            return lib.ghostty_mouse_encoder_encode(encoder, ev, out, len(out), out_len)
        finally:
            lib.ghostty_mouse_event_free(event[0])
