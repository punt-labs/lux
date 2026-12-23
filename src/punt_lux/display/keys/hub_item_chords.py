"""HubItemChords -- the chords the keymap gives Hub menu items, found by label."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.display.keys.chord import Chord

__all__ = ["HubItemChords"]


@final
class HubItemChords:
    """Own the table from a Hub menu item's label to the chord the keymap gave it.

    A Hub item the table names shows and binds the keymap's chord, whatever
    shortcut the Hub declared for it; every other item keeps its own.
    """

    _chords: dict[str, Chord]
    __slots__ = ("_chords",)

    def __new__(cls, chords: Mapping[str, Chord]) -> Self:
        self = super().__new__(cls)
        self._chords = dict(chords)
        return self

    def shortcut_for(self, label: str, declared: str) -> str:
        """Return the shortcut the item ``label`` shows and binds."""
        chord = self._chords.get(label)
        return declared if chord is None else chord.spelling()
