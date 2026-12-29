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

    from punt_lux.display.keys.display_command import DisplayCommand
    from punt_lux.display.tiling.tile_action import LayoutAction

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


@final
class KeyMap:
    """Resolve one chord to a layout action, a Display command, a Hub item, or nothing.

    The Display owns the tile and Display-command bindings. A Hub menu item that
    declares a shortcut adds one more, unless its chord is already taken or is
    one the terminal keeps: copy, paste, and off macOS the chord that resumes it.
    """

    LUX_MODIFIER: ClassVar[Modifier] = Modifier.LUX
    RESERVED_KEYS: ClassVar[frozenset[str]] = frozenset({"C", "V"})

    _bindings: dict[Chord, LayoutAction | DisplayCommand | MenuFire]
    _platform: Platform
    __slots__ = ("_bindings", "_platform")

    def __new__(
        cls,
        platform: Platform,
        bindings: Mapping[
            Chord, LayoutAction | DisplayCommand | MenuFire
        ] = MappingProxyType({}),
    ) -> Self:
        self = super().__new__(cls)
        self._platform = platform
        self._bindings = dict(bindings)
        for chord in self._bindings:
            self.require_bindable(chord, platform)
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

    def resolve(
        self, chord: Chord
    ) -> LayoutAction | DisplayCommand | MenuFire | Unbound:
        """Return what ``chord`` does."""
        return self._bindings.get(chord, Unbound.NOTHING)

    @property
    def keys(self) -> frozenset[str]:
        """Return the key names any binding uses; the only keys worth reading."""
        return frozenset(chord.key for chord in self._bindings)

    @property
    def bindings(self) -> dict[Chord, LayoutAction | DisplayCommand | MenuFire]:
        """Return a copy of every binding."""
        return dict(self._bindings)

    def _chord_of(self, item: MenuShortcut) -> Chord | None:  # PY-TS-14 OK: no chord
        """Return the chord ``item`` binds, none when it cannot bind here."""
        try:
            shortcut = Shortcut.parse(item.shortcut)
        except ValueError:
            return None
        chord = shortcut.chord
        if not shortcut.binds_on(self._platform) or not self.is_bindable(
            chord, self._platform
        ):
            return None
        return chord

    @classmethod
    def is_bindable(cls, chord: Chord, platform: Platform) -> bool:
        """Return whether ``chord`` may be a Display binding on ``platform``."""
        return cls._refusal(chord, platform) == ""

    @classmethod
    def require_bindable(cls, chord: Chord, platform: Platform) -> None:
        """Raise ``ValueError`` saying why no Display binding may use ``chord``."""
        if reason := cls._refusal(chord, platform):
            raise ValueError(reason)

    @classmethod
    def _refusal(cls, chord: Chord, platform: Platform) -> str:
        """Return why ``chord`` is no Display binding here, empty when it is.

        A Display chord is the Lux modifier plus a key, and Alt; off macOS,
        Alt+Shift and a digit is one too. ImGui folds Ctrl
        into the Lux modifier everywhere, and Shift too off macOS, so a chord that
        also asks for them could never be pressed.
        """
        alt_shift = frozenset({Modifier.ALT, Modifier.SHIFT})
        off_mac = platform is not Platform.MAC
        if off_mac and chord.modifiers == alt_shift and chord.key.isdigit():
            return ""
        spelling = chord.spelling()
        if cls.LUX_MODIFIER not in chord.modifiers:
            return (
                f"{spelling} belongs to the terminal and to typing; "
                "Display chords start with Mod"
            )
        if chord.key in cls.RESERVED_KEYS:
            return f"{spelling} is the terminal's copy or paste"
        if off_mac and chord == Chord.lux("Space"):
            return f"{spelling} resumes a paused terminal"
        if clash := platform.absorbed_by_lux & chord.modifiers:
            names = " and ".join(sorted(m.name.title() for m in clash))
            return (
                f"{spelling} also asks for {names}, which Mod already is; "
                "use Mod and Alt only"
            )
        return ""
