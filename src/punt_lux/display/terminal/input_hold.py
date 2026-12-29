"""One terminal's pause on input, until the user takes it back.

A command typed across a reconnect loses its start, so whatever follows, Enter
above all, would run a different command. Only a chord that ordinary typing
never makes lets input through again, and only for the terminal it was typed at.
"""

from __future__ import annotations

from typing import Self, final

from imgui_bundle import imgui

from punt_lux.display.terminal.keymap import (
    CTRL,
    KEYMAP,
    SHIFT,
    released_mods,
    terminal_mods,
)

__all__ = ["InputHold"]


@final
class InputHold:
    """One terminal's pause on its input; the render thread alone uses it."""

    _is_held: bool
    _is_restarted: bool  # held for having run before the Display did
    _is_resuming: bool
    __slots__ = ("_is_held", "_is_restarted", "_is_resuming")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._is_held = self._is_restarted = self._is_resuming = False
        return self

    @property
    def is_held(self) -> bool:
        """Return whether the terminal must send nothing."""
        return self._is_held

    @property
    def is_restarted(self) -> bool:
        """Return whether the pause began because the Display started again."""
        return self._is_restarted

    def restart(self) -> None:
        """Pause input: keys typed while no Display ran may be missing."""
        self._is_restarted = self._is_restarted or not self._is_held
        self.lose()

    def lose(self) -> None:
        """Pause input: some of what was typed may never have arrived."""
        self._is_held = True
        self._is_resuming = False

    def offer_resume(self) -> None:
        """Resume once the chord has been pressed and every key is up again.

        Called while the terminal has the keyboard. Waiting for the keys keeps the
        chord's own repeats and releases away from the program.
        """
        if not self._is_held:
            return
        self._is_resuming = self._is_resuming or self._is_resume_chord()
        if self._is_resuming and self._is_quiet():
            self._is_held = self._is_restarted = self._is_resuming = False

    @staticmethod
    def _is_resume_chord() -> bool:
        """Return whether Space went down this frame under Ctrl+Shift.

        A chord shorter than a frame has let go of its modifiers by the time the
        frame is read, so those let go in it count too. A space character then
        says Ctrl was already up when Space went down.
        """
        if not imgui.is_key_pressed(imgui.Key.space, repeat=False):
            return False
        held = terminal_mods()
        if held == CTRL | SHIFT:
            return True
        return held | released_mods() == CTRL | SHIFT and ord(" ") not in list(
            imgui.get_io().input_queue_characters
        )

    @staticmethod
    def _is_quiet() -> bool:
        """Return whether no key is down or coming up."""
        keys = (imgui.Key(key) for key in KEYMAP)
        return not terminal_mods() and not any(
            imgui.is_key_down(key) or imgui.is_key_released(key) for key in keys
        )
