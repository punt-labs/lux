"""KeyLayout -- the chord of every action: the defaults, then a file laid over them."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.keys.chord import Chord, Platform
from punt_lux.display.keys.default_chords import DefaultChords
from punt_lux.display.keys.display_command import DisplayCommand
from punt_lux.display.keys.hub_item_chords import HubItemChords
from punt_lux.display.keys.key_action import HubItem, KeyAction
from punt_lux.display.keys.key_listing import KeyCatalogue, KeyGroupRows
from punt_lux.display.keys.key_map import KeyMap
from punt_lux.display.keys.key_names import KeyNames
from punt_lux.display.keys.shortcut import Shortcut
from punt_lux.display.tiling.tile_action import (
    MoveToRoom,
    NameRoom,
    RenameTerminal,
    SwitchRoom,
    TileAction,
)

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

__all__ = ["KeyLayout", "Refusal"]


@dataclass(frozen=True, slots=True)
class Refusal:
    """One entry of a keymap file that was not taken, and why."""

    entry: str
    reason: str

    def message(self) -> str:
        """Return what the error list shows: the entry, the reason, the outcome."""
        return f"keymap: {self.entry}: {self.reason}; the default stays"


@final
class KeyLayout:
    """Own which chord each action has, and the file entries refused on the way.

    An entry is refused when its action or chord cannot be read, when its chord
    is one the terminal keeps, or when its chord would belong to two actions;
    the action then keeps its default. A chord two actions swap is no clash.
    """

    _platform: Platform
    _chords: dict[KeyAction, Chord]
    _refusals: tuple[Refusal, ...]
    __slots__ = ("_chords", "_platform", "_refusals")

    def __new__(
        cls,
        platform: Platform,
        chords: Mapping[KeyAction, Chord],
        refusals: Iterable[Refusal] = (),
    ) -> Self:
        self = super().__new__(cls)
        self._platform = platform
        self._chords = dict(chords)
        self._refusals = tuple(refusals)
        return self

    @classmethod
    def defaults(cls, platform: Platform) -> Self:
        """Return the layout a user who wrote no file has on ``platform``."""
        return cls(platform, DefaultChords.table(platform))

    @classmethod
    def requested(cls, platform: Platform, entries: Mapping[str, object]) -> Self:
        """Return the defaults with ``entries``, action name to chord, laid over."""
        defaults = DefaultChords.table(platform)
        asked: dict[KeyAction, Chord] = {}
        refusals: list[Refusal] = []
        for name, text in entries.items():
            try:
                action = KeyAction.named(name)
                asked[action] = cls._chord_of(platform, text)
            except ValueError as exc:
                refusals.append(Refusal(name, str(exc)))
        while clashes := cls._clashes(defaults | asked, asked):
            for action, others in clashes.items():
                chord = asked.pop(action)
                reason = f"{chord.spelling()} is also bound to {', '.join(others)}"
                refusals.append(Refusal(action.value, reason))
        return cls(platform, defaults | asked, refusals)

    @property
    def chords(self) -> dict[KeyAction, Chord]:
        """Return a copy of the chord of every action."""
        return dict(self._chords)

    def keymap(self) -> KeyMap:
        """Return the map from chord to the Display's tile and command actions."""
        return KeyMap(
            self._platform,
            {
                c: target
                for a, c in self._chords.items()
                if isinstance(
                    target := a.target,
                    TileAction
                    | SwitchRoom
                    | MoveToRoom
                    | NameRoom
                    | RenameTerminal
                    | DisplayCommand,
                )
            },
        )

    def listing(self) -> tuple[KeyGroupRows, ...]:
        """Return every action under its group, each with the chord it has now.

        The Keys panel reads this and nothing else, so a keymap file's override
        shows there and the panel cannot list a key that does not work.
        """
        return KeyCatalogue.listing(lambda a: self._chords[a].label(self._platform))

    def hub_chords(self) -> HubItemChords:
        """Return the chord of each Hub command the layout names."""
        return HubItemChords(
            {
                target: c
                for a, c in self._chords.items()
                if isinstance(target := a.target, HubItem)
            }
        )

    @property
    def refusals(self) -> tuple[Refusal, ...]:
        """Return the entries that were not taken, in the order they were met."""
        return self._refusals

    def refusing(self, more: Iterable[Refusal]) -> Self:
        """Return this layout with ``more`` refusals noted; the chords are the same."""
        return type(self)(self._platform, self._chords, (*self._refusals, *more))

    @staticmethod
    def _chord_of(platform: Platform, text: object) -> Chord:
        """Return the chord ``text`` spells, or raise ``ValueError``."""
        if not isinstance(text, str):
            msg = f'expected a chord such as "Mod+W", not {text!r}'
            raise ValueError(msg)
        shortcut = Shortcut.parse(text)
        if not shortcut.binds_on(platform):
            msg = f"{text!r} binds on the other platform; write Mod for this one"
            raise ValueError(msg)
        chord = shortcut.chord.on(platform)
        if not KeyNames.is_key(chord.key):
            msg = f"unknown key {chord.key!r}"
            raise ValueError(msg)
        KeyMap.require_bindable(chord, platform)
        return chord

    @staticmethod
    def _clashes(
        wanted: Mapping[KeyAction, Chord], asked: Mapping[KeyAction, Chord]
    ) -> dict[KeyAction, list[str]]:
        """Return each asked action whose chord another action also has, and those."""
        holders: defaultdict[Chord, list[KeyAction]] = defaultdict(list)
        for action, chord in wanted.items():
            holders[chord].append(action)
        return {
            action: sorted(a.value for a in group if a is not action)
            for group in holders.values()
            if len(group) > 1
            for action in group
            if action in asked
        }
