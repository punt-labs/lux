"""DefaultChords -- the chord each action has before a keymap file says otherwise."""

from __future__ import annotations

from typing import ClassVar, final

from punt_lux.display.keys.chord import Chord, Platform
from punt_lux.display.keys.key_action import KeyAction

__all__ = ["DefaultChords"]


@final
class DefaultChords:
    """Own the default chords, one set per platform.

    Every action is the Lux modifier plus a key: Ctrl+Shift on Linux and
    Windows, Cmd on macOS. A platform lists here only the chords that differ
    from that, for a desktop that already takes the usual one.
    """

    _KEYS: ClassVar[dict[KeyAction, str]] = {
        KeyAction.NEW_TERMINAL: "Return",
        KeyAction.CLOSE: "W",
        KeyAction.FOCUS_LEFT: "Left",
        KeyAction.FOCUS_UP: "Up",
        KeyAction.FOCUS_RIGHT: "Right",
        KeyAction.FOCUS_DOWN: "Down",
        KeyAction.SWAP_LEFT: "Home",
        KeyAction.SWAP_RIGHT: "End",
        KeyAction.SWAP_UP: "PageUp",
        KeyAction.SWAP_DOWN: "PageDown",
        KeyAction.TOGGLE_SPLIT: "J",
        KeyAction.TOGGLE_FULLSCREEN: "F",
        KeyAction.TOGGLE_FLOAT: "T",
    }
    _DIFFERENT: ClassVar[dict[Platform, dict[KeyAction, Chord]]] = {
        Platform.MAC: {},
        Platform.OTHER: {},
    }
    __slots__ = ()

    @classmethod
    def for_platform(cls, platform: Platform) -> dict[KeyAction, Chord]:
        """Return the default chord of every action on ``platform``."""
        chords = {action: Chord.lux(key) for action, key in cls._KEYS.items()}
        return chords | cls._DIFFERENT[platform]
