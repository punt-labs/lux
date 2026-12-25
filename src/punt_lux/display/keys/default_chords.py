"""DefaultChords -- the chord each action has before a keymap file says otherwise."""

from __future__ import annotations

from typing import ClassVar, final

from punt_lux.display.keys.chord import Chord, Modifier
from punt_lux.display.keys.key_action import KeyAction

__all__ = ["DefaultChords"]


@final
class DefaultChords:
    """Own the default chords: the Lux modifier plus a key, some with Alt.

    The platform decides only what the Lux modifier is: Ctrl+Shift on Linux and
    Windows, Cmd on macOS. A chord a desktop takes is moved in this table.
    """

    _KEYS: ClassVar[dict[KeyAction, str]] = {
        KeyAction.NEW_TERMINAL: "Return",
        KeyAction.PICK_TERMINAL: "Return",
        KeyAction.CLOSE: "W",
        KeyAction.DOCK_FRAME: "S",
        KeyAction.UNDOCK_FRAME: "S",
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
        KeyAction.TOGGLE_KEYS: "K",
        KeyAction.TOGGLE_NAMES: "N",
    }
    # Actions that take Alt beside the Lux modifier.
    _WITH_ALT: ClassVar[frozenset[KeyAction]] = frozenset(
        {KeyAction.PICK_TERMINAL, KeyAction.DOCK_FRAME}
    )
    __slots__ = ()

    @classmethod
    def table(cls) -> dict[KeyAction, Chord]:
        """Return the default chord of every action."""
        alt = frozenset({Modifier.LUX, Modifier.ALT})
        return {
            action: Chord(key, alt) if action in cls._WITH_ALT else Chord.lux(key)
            for action, key in cls._KEYS.items()
        }
