"""KeyDispatch -- once a frame, turn pressed chords into actions and claim them."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, Self, final

from punt_lux.display.keys.display_command import DisplayCommand
from punt_lux.display.keys.imgui_chords import ImGuiChords
from punt_lux.display.keys.key_claims import KeyClaims
from punt_lux.display.keys.key_map import KeyMap, MenuFire
from punt_lux.display.keys.shortcut_index import HubMenus, ShortcutIndex
from punt_lux.display.tiling.tile_action import (
    MoveToRoom,
    NameRoom,
    RenameTerminal,
    SwitchRoom,
    TileAction,
)

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from punt_lux.display.keys.chord import Chord
    from punt_lux.display.keys.key_map import MenuShortcut
    from punt_lux.display.keys.naming import NameEntry
    from punt_lux.display.tiling.tile_action import LayoutAction

__all__ = ["ChordSource", "CommandSink", "KeyDispatch", "MenuShortcuts", "TileSink"]


class ChordSource(Protocol):
    """Where pressed chords come from."""

    def pressed(
        self, names: Iterable[str], *, in_name_field: bool
    ) -> tuple[Chord, ...]:
        """Return the chords pressed this frame among the named keys.

        A text field keeps them all, unless it is the name field.
        """
        ...


class TileSink(Protocol):
    """What carries out a layout action."""

    def apply(self, action: LayoutAction) -> None:
        """Do what ``action`` asks."""
        ...


class CommandSink(Protocol):
    """What carries out a Display command."""

    def run(self, command: DisplayCommand) -> None:
        """Do what ``command`` asks."""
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
    _commands: CommandSink
    _menu: MenuShortcuts
    _naming: NameEntry
    _base: KeyMap
    _map: KeyMap
    _seen: Sequence[MenuShortcut]
    __slots__ = (
        "_base",
        "_chords",
        "_claims",
        "_commands",
        "_map",
        "_menu",
        "_naming",
        "_seen",
        "_tiles",
    )

    def __new__(
        cls,
        *,
        base: KeyMap,
        chords: ChordSource,
        claims: KeyClaims,
        tiles: TileSink,
        commands: CommandSink,
        menu: MenuShortcuts,
        naming: NameEntry,
    ) -> Self:
        self = super().__new__(cls)
        self._chords = chords
        self._claims = claims
        self._tiles = tiles
        self._commands = commands
        self._menu = menu
        self._naming = naming
        self._base = base
        self._map = base
        self._seen = ()
        return self

    @classmethod
    def standard(
        cls,
        *,
        keys: KeyMap,
        tiles: TileSink,
        commands: CommandSink,
        menus: HubMenus,
        naming: NameEntry,
    ) -> Self:
        """Return the Display's dispatch: ``keys``, ImGui's keys, shared claims."""
        return cls(
            base=keys,
            chords=ImGuiChords(),
            claims=KeyClaims.shared(),
            tiles=tiles,
            commands=commands,
            menu=ShortcutIndex(menus),
            naming=naming,
        )

    def run(self) -> None:
        """Handle the chords pressed this frame."""
        self._claims.begin_frame()
        self._refresh()
        chords = self._chords.pressed(
            self._map.keys, in_name_field=self._naming.is_naming
        )
        for chord in chords:
            self._handle(chord)

    def _refresh(self) -> None:
        shortcuts = self._menu.shortcuts()
        if shortcuts is not self._seen:
            self._seen = shortcuts
            self._map = self._base.with_menu(shortcuts)

    def _handle(self, chord: Chord) -> None:
        bound = self._map.resolve(chord)
        if isinstance(
            bound, TileAction | SwitchRoom | MoveToRoom | NameRoom | RenameTerminal
        ):
            self._tiles.apply(bound)
        elif isinstance(bound, DisplayCommand):
            self._commands.run(bound)
        elif isinstance(bound, MenuFire):
            self._menu.fire(bound.item_key)
        else:
            return
        self._claims.claim(chord)
        if not isinstance(bound, NameRoom | RenameTerminal):  # these open a field
            self._naming.cancel_name()  # whatever acted, the user moved on
