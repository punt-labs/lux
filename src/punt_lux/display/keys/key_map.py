"""KeyMap -- which chord does what: the Display's bindings and the Hub's."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType
from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.display.keys.chord import Chord, Modifier, Platform
from punt_lux.display.keys.shortcut import Shortcut
from punt_lux.display.tiling.tile_action import TileAction

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping

__all__ = ["KeyMap", "MenuBinding", "MenuFire", "MenuShortcut", "Unbound"]


class Unbound(Enum):
    """The answer for a chord nothing is bound to."""

    NOTHING = "nothing"


@dataclass(frozen=True, slots=True)
class MenuShortcut:
    """A Hub menu item that declared a shortcut, and the key to fire it by."""

    item_key: str
    shortcut: str


@dataclass(frozen=True, slots=True)
class MenuBinding:
    """A Hub menu item's shortcut together with the action a click on it runs."""

    shortcut: MenuShortcut
    action: Callable[[], None]


@dataclass(frozen=True, slots=True)
class MenuFire:
    """Fire the Hub menu item ``item_key`` as a click on it would."""

    item_key: str


_DISPLAY_BINDINGS: dict[str, TileAction] = {
    "W": TileAction.CLOSE,
    "Left": TileAction.FOCUS_LEFT,
    "Up": TileAction.FOCUS_UP,
    "Right": TileAction.FOCUS_RIGHT,
    "Down": TileAction.FOCUS_DOWN,
    "Home": TileAction.SWAP_LEFT,
    "End": TileAction.SWAP_RIGHT,
    "PageUp": TileAction.SWAP_UP,
    "PageDown": TileAction.SWAP_DOWN,
    "J": TileAction.TOGGLE_SPLIT,
    "F": TileAction.TOGGLE_FULLSCREEN,
    "T": TileAction.TOGGLE_FLOAT,
}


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
            self._refuse_reserved(chord)
        return self

    @classmethod
    def standard(cls, platform: Platform) -> Self:
        """Return the map holding the Display's own tile bindings."""
        return cls(
            platform,
            {Chord.lux(key): action for key, action in _DISPLAY_BINDINGS.items()},
        )

    def with_menu(self, items: Iterable[MenuShortcut]) -> Self:
        """Return this map plus the Hub items that bind, first claim winning."""
        bindings = dict(self._bindings)
        for item in items:
            chord = self._chord_of(item)
            if chord is None or chord in bindings:
                continue
            bindings[chord] = MenuFire(item.item_key)
        return type(self)(self._platform, bindings)

    @staticmethod
    def shortcut_text(action: TileAction) -> str:
        """Return ``action``'s chord as a menu item spells a shortcut: ``Mod+W``."""
        key = next(k for k, a in _DISPLAY_BINDINGS.items() if a is action)
        return f"Mod+{key}"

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
        if not shortcut.binds_on(self._platform):
            return None
        if self.LUX_MODIFIER not in chord.modifiers:
            return None
        if chord.key in self.RESERVED_KEYS:
            return None
        return chord

    @classmethod
    def _refuse_reserved(cls, chord: Chord) -> None:
        if chord.key in cls.RESERVED_KEYS and cls.LUX_MODIFIER in chord.modifiers:
            msg = f"{chord.key} under the Lux modifier is the terminal's: {chord}"
            raise ValueError(msg)
