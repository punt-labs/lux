"""Hold every terminal's input after some was lost, until the user takes it back.

A command typed across a reconnect loses its start, so whatever follows, Enter
above all, would run a different command. One lost key therefore pauses every
terminal, since focus may have moved to another shell, and only a chord that
ordinary typing never makes lets input through again.

Keys are lost when a frame reads some, a terminal on screen cannot take input,
and no terminal that can has the keyboard.
"""

from __future__ import annotations

from typing import Self, final

from imgui_bundle import imgui

from punt_lux.display.keys.key_claims import KeyClaims
from punt_lux.display.terminal.keymap import CTRL, KEYMAP, SHIFT, terminal_mods

__all__ = ["InputHold"]


@final
class InputHold:
    """One Display's pause on terminal input; the render thread alone uses it."""

    _is_held: bool
    _is_resuming: bool
    _is_missed: bool  # keys were read while a terminal could not take them
    _is_taken: bool  # a terminal that can take keys had the keyboard
    _frame: int
    __slots__ = ("_frame", "_is_held", "_is_missed", "_is_resuming", "_is_taken")

    NOTICE = (
        "Typing is paused: keys pressed while a terminal was unavailable were "
        "discarded. Press Ctrl+Shift+Space to type again."
    )

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._is_held = self._is_resuming = False
        self._is_missed = self._is_taken = False
        self._frame = -1
        return self

    @property
    def is_held(self) -> bool:
        """Return whether terminals must send nothing."""
        return self._is_held

    def lose(self) -> None:
        """Pause input: some of what was typed may never have arrived."""
        self._is_held = True
        self._is_resuming = False

    def judge(self) -> None:
        """Judge an earlier frame's reports; call before this frame sends."""
        frame = imgui.get_frame_count()
        if frame == self._frame:
            return
        if self._is_missed and not self._is_taken:
            self.lose()
        self._is_missed = self._is_taken = False
        self._frame = frame

    def unavailable(self) -> None:
        """Report a terminal on screen that cannot take input this frame."""
        self.judge()
        self._is_missed = self._is_missed or self._is_typing()

    def took(self) -> None:
        """Report that a terminal able to take input has the keyboard."""
        self.judge()
        self._is_taken = True

    def offer_resume(self) -> None:
        """Resume once the chord has been pressed and every key is up again.

        Called where the notice shows. Waiting for the keys keeps the chord's own
        repeats and releases away from the program.
        """
        if not self._is_held:
            return
        self._is_resuming = self._is_resuming or self._is_resume_chord()
        if self._is_resuming and self._is_quiet():
            self._is_held = self._is_resuming = False

    @staticmethod
    def _is_resume_chord() -> bool:
        """Return whether Ctrl+Shift+Space went down this frame."""
        return terminal_mods() == CTRL | SHIFT and imgui.is_key_pressed(
            imgui.Key.space, repeat=False
        )

    @staticmethod
    def _is_typing() -> bool:
        """Return whether this frame holds typing meant for a program."""
        io = imgui.get_io()
        if io.want_text_input or KeyClaims.shared().any_claimed:
            return False
        return bool(list(io.input_queue_characters)) or any(
            imgui.is_key_down(imgui.Key(key)) for key in KEYMAP
        )

    @staticmethod
    def _is_quiet() -> bool:
        """Return whether no key is down or coming up."""
        keys = (imgui.Key(key) for key in KEYMAP)
        return not terminal_mods() and not any(
            imgui.is_key_down(key) or imgui.is_key_released(key) for key in keys
        )
