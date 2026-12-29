"""OptionKey -- whether a Mac's Option key is Alt in the terminal being typed in."""

from __future__ import annotations

from typing import Final, Self, final

from imgui_bundle import imgui

from punt_lux.display.terminal.keymap import ALT, CTRL, SUPER

__all__ = ["OptionKey"]

# Ghostty's own default (``detectOptionAsAlt``): people who type on these two
# expect Option+B to move back a word. Every other layout needs Option for
# ordinary characters, such as @ and | on a German one.
_ALT_LAYOUTS: Final = frozenset(
    {"com.apple.keylayout.US", "com.apple.keylayout.USInternational"}
)


@final
class OptionKey:
    """Hold Option's last keyboard layout, and when typing last reached a terminal.

    Only a Mac names a layout. Elsewhere none is ever recorded, and Alt is Alt
    without asking here.
    """

    _layout: str
    _reached_in: int
    __slots__ = ("_layout", "_reached_in")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._layout = ""
        self._reached_in = -1
        return self

    @classmethod
    def shared(cls) -> OptionKey:
        """Return the Display's one record, which its terminals consult."""
        return _SHARED

    def strike(self, layout: str) -> None:
        """Record the keyboard layout in use as an Option chord goes down.

        Args:
            layout: Apple's input source id, such as ``com.apple.keylayout.US``.
        """
        self._layout = layout

    def is_alt_chord(self, mods: int) -> bool:
        """Return whether the layout makes Option Alt in a chord held with ``mods``."""
        return self._is_bare(mods) and self._layout in _ALT_LAYOUTS

    def spent_typing(self, mods: int) -> int:
        """Return the part of ``mods`` that went into typing a chord's character.

        That is Option where a known layout types with it, and nothing otherwise.
        """
        types = self._layout and self._layout not in _ALT_LAYOUTS
        return ALT if types and self._is_bare(mods) else 0

    @staticmethod
    def _is_bare(mods: int) -> bool:
        """Return whether Option is held without Ctrl or Cmd.

        With either, it types nothing on any layout, so the layout has no say.
        """
        return mods & (ALT | CTRL | SUPER) == ALT

    def note_terminal(self, *, takes_next_key: bool) -> None:
        """Record whether the terminal being painted would get the next key typed.

        Every terminal in view says so in turn, and one that would is enough.
        """
        if takes_next_key:
            self._reached_in = imgui.get_frame_count()

    @property
    def is_alt_in_terminal(self) -> bool:
        """Return whether Option is Alt for a key going down before the next frame."""
        is_reached = self._reached_in == imgui.get_frame_count()
        return is_reached and self._layout in _ALT_LAYOUTS


_SHARED = OptionKey()
