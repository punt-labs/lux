"""KeyDispatch: pressed chords become actions, and the Display claims them."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from punt_lux.display.keys.chord import Chord, Modifier, Platform
from punt_lux.display.keys.display_command import DisplayCommand
from punt_lux.display.keys.key_claims import KeyClaims
from punt_lux.display.keys.key_dispatch import KeyDispatch
from punt_lux.display.keys.key_layout import KeyLayout
from punt_lux.display.keys.key_map import MenuShortcut
from punt_lux.display.tiling.tile_action import TileAction

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from punt_lux.display.tiling.tile_action import LayoutAction


class _Chords:
    def __init__(self) -> None:
        self.down: tuple[Chord, ...] = ()
        self.asked: frozenset[str] = frozenset()
        self.in_name_field = False

    def pressed(
        self, names: Iterable[str], *, in_name_field: bool
    ) -> tuple[Chord, ...]:
        self.asked = frozenset(names)
        self.in_name_field = in_name_field
        return self.down


class _Naming:
    def __init__(self) -> None:
        self.is_naming = False
        self.cancels = 0

    def cancel_name(self) -> None:
        self.cancels += 1


class _Tiles:
    def __init__(self) -> None:
        self.applied: list[LayoutAction] = []

    def apply(self, action: LayoutAction) -> None:
        self.applied.append(action)


class _Commands:
    def __init__(self) -> None:
        self.run_commands: list[DisplayCommand] = []

    def run(self, command: DisplayCommand) -> None:
        self.run_commands.append(command)


class _Menu:
    def __init__(self, items: Sequence[MenuShortcut] = ()) -> None:
        self.items = tuple(items)
        self.fired: list[str] = []

    def shortcuts(self) -> Sequence[MenuShortcut]:
        return self.items

    def fire(self, item_key: str) -> None:
        self.fired.append(item_key)


def _rig(
    menu: _Menu | None = None,
) -> tuple[KeyDispatch, _Chords, _Tiles, _Menu, KeyClaims]:
    dispatch, chords, tiles, menu, claims, _commands = _rig_with_commands(menu)
    return dispatch, chords, tiles, menu, claims


def _rig_with_commands(
    menu: _Menu | None = None,
) -> tuple[KeyDispatch, _Chords, _Tiles, _Menu, KeyClaims, _Commands]:
    chords, tiles, claims, commands = _Chords(), _Tiles(), KeyClaims(), _Commands()
    menu = menu or _Menu()
    dispatch = KeyDispatch(
        base=KeyLayout.defaults(Platform.OTHER).keymap(),
        chords=chords,
        claims=claims,
        tiles=tiles,
        commands=commands,
        menu=menu,
        naming=_Naming(),
    )
    return dispatch, chords, tiles, menu, claims, commands


def test_a_display_command_chord_runs_the_command_and_is_claimed() -> None:
    dispatch, chords, tiles, _menu, claims, commands = _rig_with_commands()
    chords.down = (Chord.lux("K"), Chord.lux("N"))
    dispatch.run()
    assert commands.run_commands == [
        DisplayCommand.SHOW_KEYS,
        DisplayCommand.TOGGLE_NAMES,
    ]
    assert tiles.applied == []
    assert claims.is_claimed(Chord.lux("K"))


def test_a_display_chord_applies_its_action_and_is_claimed() -> None:
    dispatch, chords, tiles, _menu, claims = _rig()
    chords.down = (Chord.lux("W"),)
    dispatch.run()
    assert tiles.applied == [TileAction.CLOSE]
    assert claims.is_claimed(Chord.lux("W"))


def test_a_hub_item_chord_fires_the_item_and_is_claimed() -> None:
    dispatch, chords, tiles, menu, claims = _rig(
        _Menu([MenuShortcut("pty:new", "Mod+Return")])
    )
    chords.down = (Chord.lux("Return"),)
    dispatch.run()
    assert menu.fired == ["pty:new"]
    assert tiles.applied == []
    assert claims.any_claimed


def test_an_unbound_chord_is_not_claimed() -> None:
    dispatch, chords, tiles, menu, claims = _rig()
    chords.down = (Chord("C", frozenset({Modifier.CTRL})),)
    dispatch.run()
    assert not claims.any_claimed
    assert tiles.applied == []
    assert menu.fired == []


def test_a_quiet_frame_forgets_last_frames_claims() -> None:
    dispatch, chords, _tiles, _menu, claims = _rig()
    chords.down = (Chord.lux("W"),)
    dispatch.run()
    chords.down = ()
    dispatch.run()
    assert not claims.any_claimed


def test_only_bound_keys_are_read() -> None:
    dispatch, chords, _tiles, menu, _claims = _rig()
    dispatch.run()
    assert "Q" not in chords.asked
    menu.items = (MenuShortcut("pty:new", "Mod+Q"),)
    dispatch.run()
    assert "Q" in chords.asked


@pytest.mark.parametrize("is_naming", [False, True])
def test_the_chords_are_told_whether_a_name_is_being_typed(
    is_naming: bool,
) -> None:
    chords, naming = _Chords(), _Naming()
    naming.is_naming = is_naming
    KeyDispatch(
        base=KeyLayout.defaults(Platform.OTHER).keymap(),
        chords=chords,
        claims=KeyClaims(),
        tiles=_Tiles(),
        commands=_Commands(),
        menu=_Menu(),
        naming=naming,
    ).run()

    assert chords.in_name_field is is_naming


@pytest.mark.parametrize(("key", "cancels"), [("W", 1), ("K", 1), (".", 0), ("F9", 0)])
def test_any_chord_that_acts_but_naming_gives_up_the_name_field(
    key: str, cancels: int
) -> None:
    chords, naming = _Chords(), _Naming()
    chords.down = (Chord.lux(key),)
    KeyDispatch(
        base=KeyLayout.defaults(Platform.OTHER).keymap(),
        chords=chords,
        claims=KeyClaims(),
        tiles=_Tiles(),
        commands=_Commands(),
        menu=_Menu(),
        naming=naming,
    ).run()

    assert naming.cancels == cancels
