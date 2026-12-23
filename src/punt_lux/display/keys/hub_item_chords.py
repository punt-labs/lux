"""HubItemChords -- the chords the keymap gives Hub commands, found by leaf id."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.keys.key_action import HubItem

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.display.keys.chord import Chord

__all__ = ["HubItemChords"]


@final
class HubItemChords:
    """Own the table from a Hub command to the chord the keymap gave it.

    A command is known by the callback id its owner registered it under. The
    Hub sends that inside a leaf id that also names the leaf's kind and its
    owning connection, so the table is asked with that leaf id. A label can
    change (a menu leads it with its machine while two machines show), the
    callback id does not.

    A command the table names shows and binds the keymap's chord, whatever
    shortcut the Hub declared for it, on every connection that offers it. Every
    other item keeps its own, an agent's menu item with the same id included.
    """

    _chords: dict[HubItem, Chord]
    __slots__ = ("_chords",)

    def __new__(cls, chords: Mapping[HubItem, Chord]) -> Self:
        self = super().__new__(cls)
        self._chords = dict(chords)
        return self

    def shortcut_for(self, item_id: str, declared: str) -> str:
        """Return the shortcut the item with the leaf id ``item_id`` shows and binds."""
        chord = self._chords.get(HubItem.named_by(item_id))
        return declared if chord is None else chord.spelling()
