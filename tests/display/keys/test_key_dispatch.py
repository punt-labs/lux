"""KeyDispatch: pressed chords become actions, and the Display claims them."""

from __future__ import annotations

from typing import TYPE_CHECKING

from punt_lux.display.keys.chord import Chord, Modifier, Platform
from punt_lux.display.keys.key_claims import KeyClaims
from punt_lux.display.keys.key_dispatch import KeyDispatch
from punt_lux.display.keys.key_layout import KeyLayout
from punt_lux.display.keys.key_map import MenuShortcut
from punt_lux.display.tiling.tile_action import TileAction

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence


class _Chords:
    def __init__(self) -> None:
        self.down: tuple[Chord, ...] = ()
        self.asked: frozenset[str] = frozenset()

    def pressed(self, names: Iterable[str]) -> tuple[Chord, ...]:
        self.asked = frozenset(names)
        return self.down


class _Tiles:
    def __init__(self) -> None:
        self.applied: list[TileAction] = []

    def apply(self, action: TileAction) -> None:
        self.applied.append(action)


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
    chords, tiles, claims = _Chords(), _Tiles(), KeyClaims()
    menu = menu or _Menu()
    dispatch = KeyDispatch(
        base=KeyLayout.defaults(Platform.OTHER).keymap(),
        chords=chords,
        claims=claims,
        tiles=tiles,
        menu=menu,
    )
    return dispatch, chords, tiles, menu, claims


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
    assert "Return" not in chords.asked
    menu.items = (MenuShortcut("pty:new", "Mod+Return"),)
    dispatch.run()
    assert "Return" in chords.asked
