"""OptionKey -- whether a Mac's Option key is Alt in the terminal being typed in."""

from __future__ import annotations

from typing import Final, Self, final

from imgui_bundle import imgui

__all__ = ["OptionKey"]

# Ghostty's own default (``detectOptionAsAlt``): people who type on these two
# expect Option+B to move back a word. Every other layout needs Option for
# ordinary characters, such as @ and | on a German one.
_ALT_LAYOUTS: Final = frozenset(
    {"com.apple.keylayout.US", "com.apple.keylayout.USInternational"}
)


@final
class OptionKey:
    """Hold the layout Option was last struck on and the frame a terminal read keys.

    Only a Mac names a layout. Elsewhere none is ever recorded, and Alt is Alt
    without asking here.
    """

    _layout: str
    _read_in: int
    __slots__ = ("_layout", "_read_in")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._layout = ""
        self._read_in = -1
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

    @property
    def is_alt(self) -> bool:
        """Return whether Option is Alt, rather than a way to type characters."""
        return self._layout in _ALT_LAYOUTS

    def read_by_terminal(self) -> None:
        """Record that a terminal reads the keyboard in this frame."""
        self._read_in = imgui.get_frame_count()

    @property
    def is_alt_in_terminal(self) -> bool:
        """Return whether Option is Alt for a key going down before the next frame."""
        return self.is_alt and self._read_in == imgui.get_frame_count()


_SHARED = OptionKey()
