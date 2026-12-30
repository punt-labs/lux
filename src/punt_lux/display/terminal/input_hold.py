"""One terminal's pause on input, until the user takes it back.

A command typed across a reconnect loses its start, so whatever follows, Enter
above all, would run a different command. Only a chord that ordinary typing
never makes lets input through again, and only for the terminal it was typed at.
"""

from __future__ import annotations

from typing import Self, final

from imgui_bundle import imgui

from punt_lux.display.terminal.keymap import CTRL, KEYMAP, SHIFT, terminal_mods
from punt_lux.display.terminal.pause_line import PauseLine
from punt_lux.display.theme.worn_palette import WornPalette

__all__ = ["InputHold"]


@final
class InputHold:
    """One terminal's pause on its input; the render thread alone uses it."""

    _is_held: bool
    _is_resuming: bool
    _is_typed_at: bool  # a key has been dropped since the pause began
    __slots__ = ("_is_held", "_is_resuming", "_is_typed_at")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._is_held = self._is_resuming = self._is_typed_at = False
        return self

    @property
    def is_held(self) -> bool:
        """Return whether the terminal must send nothing."""
        return self._is_held

    @property
    def line(self) -> PauseLine:
        """Return what a paused terminal shows, in the theme worn now."""
        palette = WornPalette.current()
        if self._is_typed_at:
            return PauseLine.after_typing(palette)
        return PauseLine.at_rest(palette)

    def lose(self) -> None:
        """Pause input: some of what was typed may never have arrived."""
        self._is_held = True
        self._is_resuming = False

    def typed_at(self) -> None:
        """Note keys dropped by the pause, unless they are the chord ending it."""
        self._is_typed_at = self._is_typed_at or (
            self._is_held and not self._is_resuming
        )

    def offer_resume(self) -> None:
        """Resume once the chord has been pressed and every key is up again.

        Called while the terminal has the keyboard. Waiting for the keys keeps the
        chord's own repeats and releases away from the program.
        """
        if not self._is_held:
            return
        self._is_resuming = self._is_resuming or self._is_resume_chord()
        if self._is_resuming and self._is_quiet():
            self._is_held = self._is_resuming = self._is_typed_at = False

    @staticmethod
    def _is_resume_chord() -> bool:
        """Return whether Ctrl+Shift+Space went down this frame."""
        return terminal_mods() == CTRL | SHIFT and imgui.is_key_pressed(
            imgui.Key.space, repeat=False
        )

    @staticmethod
    def _is_quiet() -> bool:
        """Return whether no key is down or coming up."""
        keys = (imgui.Key(key) for key in KEYMAP)
        return not terminal_mods() and not any(
            imgui.is_key_down(key) or imgui.is_key_released(key) for key in keys
        )
