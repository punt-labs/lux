"""DefaultChords -- the chord each action has before a keymap file says otherwise."""

from __future__ import annotations

from typing import ClassVar, final

from punt_lux.display.keys.chord import Chord, Modifier, Platform
from punt_lux.display.keys.key_action import KeyAction

__all__ = ["DefaultChords"]


@final
class DefaultChords:
    """Own the default chords: the Lux modifier plus a key, some with Alt.

    The Lux modifier is Ctrl+Shift on Linux and Windows, Cmd on macOS. Moving a
    frame to a Room is Alt+Shift and the digit on Linux and Windows, where
    desktops take Ctrl+Shift+Alt and a digit; macOS keeps Cmd+Option, since
    Option+Shift types characters. A chord a desktop takes is moved in this table.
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
        KeyAction.ROOM_1: "1",
        KeyAction.ROOM_2: "2",
        KeyAction.ROOM_3: "3",
        KeyAction.ROOM_4: "4",
        KeyAction.ROOM_5: "5",
        KeyAction.ROOM_6: "6",
        KeyAction.ROOM_7: "7",
        KeyAction.ROOM_8: "8",
        KeyAction.ROOM_9: "9",
        KeyAction.ROOM_10: "0",
        KeyAction.TO_ROOM_1: "1",
        KeyAction.TO_ROOM_2: "2",
        KeyAction.TO_ROOM_3: "3",
        KeyAction.TO_ROOM_4: "4",
        KeyAction.TO_ROOM_5: "5",
        KeyAction.TO_ROOM_6: "6",
        KeyAction.TO_ROOM_7: "7",
        KeyAction.TO_ROOM_8: "8",
        KeyAction.TO_ROOM_9: "9",
        KeyAction.TO_ROOM_10: "0",
        KeyAction.NAME_ROOM: ".",
        KeyAction.RENAME_TERMINAL: ",",
    }
    # Actions that take Alt beside the Lux modifier.
    _WITH_ALT: ClassVar[frozenset[KeyAction]] = frozenset(
        {
            KeyAction.PICK_TERMINAL,
            KeyAction.DOCK_FRAME,
        }
    )
    _MOVES: ClassVar[frozenset[KeyAction]] = frozenset(
        {
            KeyAction.TO_ROOM_1,
            KeyAction.TO_ROOM_2,
            KeyAction.TO_ROOM_3,
            KeyAction.TO_ROOM_4,
            KeyAction.TO_ROOM_5,
            KeyAction.TO_ROOM_6,
            KeyAction.TO_ROOM_7,
            KeyAction.TO_ROOM_8,
            KeyAction.TO_ROOM_9,
            KeyAction.TO_ROOM_10,
        }
    )
    __slots__ = ()

    @classmethod
    def table(cls, platform: Platform) -> dict[KeyAction, Chord]:
        """Return the default chord of every action on ``platform``."""
        alt = frozenset({Modifier.LUX, Modifier.ALT})
        move = alt
        if platform is not Platform.MAC:
            move = frozenset({Modifier.ALT, Modifier.SHIFT})
        held = dict.fromkeys(cls._WITH_ALT, alt) | dict.fromkeys(cls._MOVES, move)
        lux = frozenset({Modifier.LUX})
        return {
            action: Chord(key, held.get(action, lux))
            for action, key in cls._KEYS.items()
        }
