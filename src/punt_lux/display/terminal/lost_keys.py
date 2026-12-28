"""Notice keys that no terminal could take.

Keys are lost when a frame reads some, a terminal on screen cannot take input,
and no terminal that can has the keyboard. Keys the Display took for itself,
such as the chord that opens a terminal, are no terminal's to lose.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from imgui_bundle import imgui

from punt_lux.display.keys.key_claims import KeyClaims
from punt_lux.display.terminal.keymap import KEYMAP

if TYPE_CHECKING:
    from collections.abc import Callable

__all__ = ["LostKeys"]


@final
class LostKeys:
    """One Display's watch for discarded keys; the render thread alone uses it."""

    _on_loss: Callable[[], None]
    _is_missed: bool  # keys were read while a terminal could not take them
    _is_taken: bool  # a terminal that can take keys had the keyboard
    _frame: int
    __slots__ = ("_frame", "_is_missed", "_is_taken", "_on_loss")

    def __new__(cls, on_loss: Callable[[], None]) -> Self:
        self = super().__new__(cls)
        self._on_loss = on_loss
        self._is_missed = self._is_taken = False
        self._frame = -1
        return self

    def judge(self) -> None:
        """Judge an earlier frame's reports; call before this frame sends."""
        frame = imgui.get_frame_count()
        if frame == self._frame:
            return
        if self._is_missed and not self._is_taken:
            self._on_loss()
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

    @staticmethod
    def _is_typing() -> bool:
        """Return whether this frame holds typing meant for a program."""
        io, claims = imgui.get_io(), KeyClaims.shared()
        if io.want_text_input or claims.any_claimed or claims.is_panel_read:
            return False
        if any(imgui.is_key_down(imgui.Key(k)) for k, _ in claims.unwithheld(KEYMAP)):
            return True
        # Characters alone, while a key is withheld, are that key's repeats.
        return not claims.is_withholding and bool(list(io.input_queue_characters))
