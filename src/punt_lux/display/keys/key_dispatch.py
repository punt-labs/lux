"""KeyDispatch -- once a frame, turn pressed chords into actions and claim them."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, Self, final

from punt_lux.display.keys.imgui_chords import ImGuiChords
from punt_lux.display.keys.key_claims import KeyClaims
from punt_lux.display.keys.key_map import KeyMap, MenuFire
from punt_lux.display.keys.shortcut_index import HubMenus, ShortcutIndex
from punt_lux.display.tiling.tile_action import TileAction

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from punt_lux.display.keys.chord import Chord
    from punt_lux.display.keys.key_layout import KeyLayout
    from punt_lux.display.keys.key_map import MenuShortcut

__all__ = ["ChordSource", "KeyDispatch", "MenuShortcuts", "TileSink"]


class ChordSource(Protocol):
    """Where pressed chords come from."""

    def pressed(self, names: Iterable[str]) -> tuple[Chord, ...]:
        """Return the chords pressed this frame among the named keys."""
        ...


class TileSink(Protocol):
    """What carries out a tile action."""

    def apply(self, action: TileAction) -> None:
        """Do what ``action`` asks."""
        ...


class MenuShortcuts(Protocol):
    """The Hub menu items that declared a shortcut, and how to fire one."""

    def shortcuts(self) -> Sequence[MenuShortcut]:
        """Return the items now bound; the same object while they are unchanged."""
        ...

    def fire(self, item_key: str) -> None:
        """Fire the item as a click on it would."""
        ...


@final
class KeyDispatch:
    """Resolve this frame's chords, act on them, and claim them.

    ``KeyClaims`` is filled here, before any frame paints, so a terminal skips
    what the Display consumed.
    """

    _chords: ChordSource
    _claims: KeyClaims
    _tiles: TileSink
    _menu: MenuShortcuts
    _base: KeyMap
    _map: KeyMap
    _seen: Sequence[MenuShortcut]
    __slots__ = ("_base", "_chords", "_claims", "_map", "_menu", "_seen", "_tiles")

    def __new__(
        cls,
        *,
        base: KeyMap,
        chords: ChordSource,
        claims: KeyClaims,
        tiles: TileSink,
        menu: MenuShortcuts,
    ) -> Self:
        self = super().__new__(cls)
        self._chords = chords
        self._claims = claims
        self._tiles = tiles
        self._menu = menu
        self._base = base
        self._map = base
        self._seen = ()
        return self

    @classmethod
    def standard(cls, *, layout: KeyLayout, tiles: TileSink, menus: HubMenus) -> Self:
        """Return the Display's dispatch: ``layout``'s chords, ImGui's keys, claims."""
        return cls(
            base=layout.keymap(),
            chords=ImGuiChords(),
            claims=KeyClaims.shared(),
            tiles=tiles,
            menu=ShortcutIndex(menus, layout.hub_chords()),
        )

    def run(self) -> None:
        """Handle the chords pressed this frame."""
        self._claims.begin_frame()
        self._refresh()
        for chord in self._chords.pressed(self._map.keys):
            self._handle(chord)

    def _refresh(self) -> None:
        shortcuts = self._menu.shortcuts()
        if shortcuts is not self._seen:
            self._seen = shortcuts
            self._map = self._base.with_menu(shortcuts)

    def _handle(self, chord: Chord) -> None:
        bound = self._map.resolve(chord)
        if isinstance(bound, TileAction):
            self._tiles.apply(bound)
        elif isinstance(bound, MenuFire):
            self._menu.fire(bound.item_key)
        else:
            return
        self._claims.claim(chord)
