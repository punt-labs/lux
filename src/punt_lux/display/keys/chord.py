"""Chord -- a key plus the logical modifiers held with it."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

__all__ = ["Chord", "Modifier", "Platform"]


class Platform(Enum):
    """Where the Display runs, as far as key spelling is concerned."""

    MAC = "mac"
    OTHER = "other"

    @classmethod
    def current(cls) -> Platform:
        """Return the platform this process runs on."""
        return cls.MAC if sys.platform == "darwin" else cls.OTHER

    @property
    def quit_shortcut(self) -> str:
        """Return Quit's key as a menu names it; empty where the system has none."""
        return "Cmd+Q" if self is Platform.MAC else ""

    @property
    def absorbed_by_lux(self) -> frozenset[Modifier]:
        """Return the modifiers a press reports as the Lux modifier, never alone.

        Ctrl is part of it everywhere; Shift is too off macOS, where the Lux
        modifier is Ctrl+Shift. A chord asking for one beside Lux cannot be pressed.
        """
        if self is Platform.MAC:
            return frozenset({Modifier.CTRL})
        return frozenset({Modifier.CTRL, Modifier.SHIFT})


class Modifier(Enum):
    """A logical modifier; ``LUX`` is Ctrl+Shift together, or Cmd on macOS."""

    LUX = "lux"
    CTRL = "ctrl"
    ALT = "alt"
    SHIFT = "shift"


_SPELLING_ORDER = (Modifier.LUX, Modifier.CTRL, Modifier.ALT, Modifier.SHIFT)


@dataclass(frozen=True, slots=True)
class Chord:
    """One key pressed with a set of modifiers.

    ``key`` is the key's name as a menu spells it: ``Return``, ``W``, ``Left``,
    ``PageUp``.
    """

    key: str
    modifiers: frozenset[Modifier] = frozenset()

    @classmethod
    def lux(cls, key: str) -> Chord:
        """Return ``key`` under the Lux modifier alone."""
        return cls(key, frozenset({Modifier.LUX}))

    def on(self, platform: Platform) -> Chord:
        """Return this chord with Ctrl+Shift spelled as the Lux modifier it means.

        Off macOS the Lux modifier is Ctrl+Shift, and a press reports as Lux, so a
        chord written with both is the Lux chord. On macOS they stay as written.
        """
        pair = {Modifier.CTRL, Modifier.SHIFT}
        if platform is Platform.MAC or not pair <= self.modifiers:
            return self
        return Chord(self.key, (self.modifiers - pair) | {Modifier.LUX})

    def label(self, platform: Platform) -> str:
        """Return the chord as a menu shows it: ``Ctrl+Shift+W``, ``Cmd+W``."""
        return self._joined(lambda m: self._modifier_label(m, platform))

    def spelling(self) -> str:
        """Return the chord as a menu item's ``shortcut`` spells it: ``Mod+W``."""
        return self._joined(self._modifier_word)

    def _joined(self, word_of: Callable[[Modifier], str]) -> str:
        parts = [word_of(m) for m in _SPELLING_ORDER if m in self.modifiers]
        return "+".join([*parts, self.key])

    @staticmethod
    def _modifier_word(modifier: Modifier) -> str:
        return "Mod" if modifier is Modifier.LUX else modifier.name.capitalize()

    @staticmethod
    def _modifier_label(modifier: Modifier, platform: Platform) -> str:
        if modifier is Modifier.LUX:
            return "Cmd" if platform is Platform.MAC else "Ctrl+Shift"
        return modifier.name.capitalize()
