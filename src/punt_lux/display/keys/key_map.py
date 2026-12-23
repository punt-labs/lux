"""KeyMap -- which chord does what: the Display's bindings and the Hub's."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType
from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.display.keys.chord import Chord, Modifier, Platform
from punt_lux.display.keys.shortcut import Shortcut

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping

    from punt_lux.display.tiling.tile_action import TileAction

__all__ = ["KeyMap", "MenuBinding", "MenuFire", "MenuShortcut", "Unbound"]


class Unbound(Enum):
    """The answer for a chord nothing is bound to."""

    NOTHING = "nothing"


@dataclass(frozen=True, slots=True)
class MenuShortcut:
    """A Hub menu item that declared a shortcut, and the key to fire it by."""

    item_key: str
    shortcut: str

    @property
    def label(self) -> str:
        """Return the text the item shows: its key before any ``##`` salt."""
        return self.item_key.split("##", 1)[0].replace(chr(0x200B), "")


@dataclass(frozen=True, slots=True)
class MenuBinding:
    """A Hub menu item's shortcut together with the action a click on it runs."""

    shortcut: MenuShortcut
    action: Callable[[], None]


@dataclass(frozen=True, slots=True)
class MenuFire:
    """Fire the Hub menu item ``item_key`` as a click on it would."""

    item_key: str


@final
class KeyMap:
    """Resolve one chord to a tile action, a Hub menu item, or nothing.

    The Display owns the tile bindings. A Hub menu item that declares a shortcut
    adds one more, unless its chord is already taken or is the terminal's copy
    or paste, which no binding may use.
    """

    LUX_MODIFIER: ClassVar[Modifier] = Modifier.LUX
    RESERVED_KEYS: ClassVar[frozenset[str]] = frozenset({"C", "V"})

    _bindings: dict[Chord, TileAction | MenuFire]
    _platform: Platform
    __slots__ = ("_bindings", "_platform")

    def __new__(
        cls,
        platform: Platform,
        bindings: Mapping[Chord, TileAction | MenuFire] = MappingProxyType({}),
    ) -> Self:
        self = super().__new__(cls)
        self._platform = platform
        self._bindings = dict(bindings)
        for chord in self._bindings:
            self.require_bindable(chord)
        return self

    def with_menu(self, items: Iterable[MenuShortcut]) -> Self:
        """Return this map plus the Hub items that bind, first claim winning."""
        bindings = dict(self._bindings)
        for item in items:
            chord = self._chord_of(item)
            if chord is None or chord in bindings:
                continue
            bindings[chord] = MenuFire(item.item_key)
        return type(self)(self._platform, bindings)

    def resolve(self, chord: Chord) -> TileAction | MenuFire | Unbound:
        """Return what ``chord`` does."""
        return self._bindings.get(chord, Unbound.NOTHING)

    @property
    def keys(self) -> frozenset[str]:
        """Return the key names any binding uses; the only keys worth reading."""
        return frozenset(chord.key for chord in self._bindings)

    @property
    def bindings(self) -> dict[Chord, TileAction | MenuFire]:
        """Return a copy of every binding."""
        return dict(self._bindings)

    def _chord_of(self, item: MenuShortcut) -> Chord | None:  # PY-TS-14 OK: no chord
        """Return the chord ``item`` binds, none when it cannot bind here."""
        try:
            shortcut = Shortcut.parse(item.shortcut)
        except ValueError:
            return None
        chord = shortcut.chord
        if not shortcut.binds_on(self._platform) or not self.is_bindable(chord):
            return None
        return chord

    @classmethod
    def is_bindable(cls, chord: Chord) -> bool:
        """Return whether ``chord`` may be a Display binding.

        It must carry the Lux modifier, and Lux+C and Lux+V are the terminal's.
        """
        return (
            cls.LUX_MODIFIER in chord.modifiers and chord.key not in cls.RESERVED_KEYS
        )

    @classmethod
    def require_bindable(cls, chord: Chord) -> None:
        """Raise ``ValueError`` for a chord no Display binding may use."""
        if cls.LUX_MODIFIER not in chord.modifiers:
            msg = (
                f"{chord.spelling()} belongs to the terminal and to typing; "
                "Display chords start with Mod"
            )
            raise ValueError(msg)
        if chord.key in cls.RESERVED_KEYS:
            msg = f"{chord.spelling()} is the terminal's copy or paste"
            raise ValueError(msg)
