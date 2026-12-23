"""Shortcut -- a menu item's ``shortcut`` string, parsed into a chord."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Self

from punt_lux.display.keys.chord import Chord, Modifier, Platform

__all__ = ["Shortcut"]

_MODIFIER_WORDS = {
    "mod": Modifier.LUX,
    "cmd": Modifier.LUX,
    "ctrl": Modifier.CTRL,
    "alt": Modifier.ALT,
    "shift": Modifier.SHIFT,
}
# Key names as a chord spells them, found by their lowercase.
_KEY_NAMES = {
    name.lower(): name
    for name in (
        "Return",
        "Left",
        "Right",
        "Up",
        "Down",
        "Home",
        "End",
        "PageUp",
        "PageDown",
        "Tab",
        "Space",
        "Escape",
        "Backspace",
        "Delete",
        "Insert",
        *(f"F{n}" for n in range(1, 13)),
    )
}
# A literal ``Cmd+`` or ``Ctrl+`` binds only where that key exists.
_PLATFORM_OF_WORD = {"cmd": Platform.MAC, "ctrl": Platform.OTHER}


@dataclass(frozen=True, slots=True)
class Shortcut:
    """What a menu item's shortcut string asks for.

    ``Mod+Return`` is the Lux modifier on every platform. A literal ``Cmd+Q``
    binds on macOS only and ``Ctrl+Q`` elsewhere only; on the other platform
    the string stays a label.
    """

    text: str
    chord: Chord
    only_on: Platform | None  # PY-TS-14 OK: None means every platform

    @classmethod
    def parse(cls, text: str) -> Self:
        """Return the shortcut ``text`` spells, or raise ``ValueError``."""
        *words, key = text.split("+")
        if not key or any(w.lower() not in _MODIFIER_WORDS for w in words):
            msg = f"unreadable shortcut: {text!r}"
            raise ValueError(msg)
        modifiers = frozenset(_MODIFIER_WORDS[w.lower()] for w in words)
        only = {
            _PLATFORM_OF_WORD[w.lower()]
            for w in words
            if w.lower() in _PLATFORM_OF_WORD
        }
        if len(only) > 1:
            msg = f"shortcut binds on no platform: {text!r}"
            raise ValueError(msg)
        chord = Chord(cls._key_name(key), modifiers)
        return cls(text, chord, only.pop() if only else None)

    @staticmethod
    def is_key(name: str) -> bool:
        """Return whether ``name`` is a key the Display reads."""
        return len(name) == 1 or name in _KEY_NAMES.values()

    @staticmethod
    def _key_name(key: str) -> str:
        """Return ``key`` as a chord spells it: ``c`` is ``C``."""
        if len(key) == 1:
            return key.upper()
        return _KEY_NAMES.get(key.lower(), key)

    @classmethod
    def shown(cls, text: str, platform: Platform) -> str:
        """Return ``text`` as a menu shows it; an unreadable one stays as sent."""
        try:
            return cls.parse(text).label(platform)
        except ValueError:
            return text

    def binds_on(self, platform: Platform) -> bool:
        """Return whether a press of this chord can fire the item on ``platform``."""
        return self.only_on is None or self.only_on is platform

    def label(self, platform: Platform) -> str:
        """Return the text a menu shows beside the item."""
        if self.chord.modifiers == frozenset({Modifier.LUX}) and self.only_on is None:
            return self.chord.label(platform)
        return self.text
