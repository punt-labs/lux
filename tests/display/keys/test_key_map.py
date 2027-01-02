"""KeyMap: every row of DES-129 section 6, and the reserved clipboard keys."""

from __future__ import annotations

import pytest

from punt_lux.display.keys.chord import Chord, Modifier, Platform
from punt_lux.display.keys.display_command import DisplayCommand
from punt_lux.display.keys.key_layout import KeyLayout
from punt_lux.display.keys.key_map import KeyMap, MenuFire, MenuShortcut, Unbound
from punt_lux.display.tiling.tile_action import (
    MoveToRoom,
    SwitchRoom,
    TileAction,
)

NEW_TERMINAL = MenuShortcut("pty:new:shell", "Mod+Return")


@pytest.fixture(params=list(Platform))
def key_map(request: pytest.FixtureRequest) -> KeyMap:
    return KeyLayout.defaults(request.param).keymap()


@pytest.fixture
def move_modifiers(key_map: KeyMap) -> frozenset[Modifier]:
    """Return what Move to Room is held with on the map's platform."""
    held = (c for c, a in key_map.bindings.items() if a == MoveToRoom(1))
    return next(held).modifiers


@pytest.mark.parametrize(
    ("key", "action"),
    [
        ("W", TileAction.CLOSE),
        ("Left", TileAction.FOCUS_LEFT),
        ("Up", TileAction.FOCUS_UP),
        ("Right", TileAction.FOCUS_RIGHT),
        ("Down", TileAction.FOCUS_DOWN),
        ("Home", TileAction.SWAP_LEFT),
        ("End", TileAction.SWAP_RIGHT),
        ("PageUp", TileAction.SWAP_UP),
        ("PageDown", TileAction.SWAP_DOWN),
        ("J", TileAction.TOGGLE_SPLIT),
        ("F", TileAction.TOGGLE_FULLSCREEN),
        ("T", TileAction.TOGGLE_FLOAT),
    ],
)
def test_display_owned_chord_resolves_to_its_tile_action(
    key_map: KeyMap, key: str, action: TileAction
) -> None:
    assert key_map.resolve(Chord.lux(key)) is action


def test_every_tile_action_has_a_chord(key_map: KeyMap) -> None:
    tiles = {b for b in key_map.bindings.values() if isinstance(b, TileAction)}
    assert tiles == set(TileAction)


def test_every_display_command_has_a_chord(key_map: KeyMap) -> None:
    commands = {b for b in key_map.bindings.values() if isinstance(b, DisplayCommand)}
    assert commands == set(DisplayCommand)


def test_hub_item_with_mod_return_fires_on_lux_return(key_map: KeyMap) -> None:
    mapped = key_map.with_menu([NEW_TERMINAL])
    assert mapped.resolve(Chord.lux("Return")) == MenuFire("pty:new:shell")


@pytest.mark.parametrize(
    "chord",
    [
        Chord("C", frozenset({Modifier.CTRL})),
        Chord("Tab"),
        Chord("W", frozenset({Modifier.CTRL})),
        Chord("W", frozenset({Modifier.LUX, Modifier.ALT})),
        Chord("PageUp", frozenset({Modifier.SHIFT})),
        Chord("Left", frozenset({Modifier.LUX, Modifier.SHIFT})),
    ],
)
def test_unclaimed_chords_resolve_to_nothing(key_map: KeyMap, chord: Chord) -> None:
    assert key_map.resolve(chord) is Unbound.NOTHING


def test_no_display_binding_uses_c_or_v_under_the_lux_modifier(
    key_map: KeyMap,
) -> None:
    taken = {
        chord.key
        for chord in key_map.bindings
        if KeyMap.LUX_MODIFIER in chord.modifiers
    }
    assert not taken & {"C", "V"}


@pytest.mark.parametrize("key", ["C", "V"])
def test_hub_item_cannot_bind_c_or_v_under_the_lux_modifier(
    key_map: KeyMap, key: str
) -> None:
    mapped = key_map.with_menu([MenuShortcut("copy", f"Mod+{key}")])
    assert mapped.resolve(Chord.lux(key)) is Unbound.NOTHING


@pytest.mark.parametrize("key", ["C", "V"])
def test_building_a_map_with_a_c_or_v_binding_raises(key: str) -> None:
    with pytest.raises(ValueError, match="terminal's"):
        KeyMap(Platform.OTHER, {Chord.lux(key): TileAction.CLOSE})


def test_hub_item_cannot_take_a_display_chord(key_map: KeyMap) -> None:
    mapped = key_map.with_menu([MenuShortcut("steal", "Mod+W")])
    assert mapped.resolve(Chord.lux("W")) is TileAction.CLOSE


def test_first_hub_item_keeps_a_contested_chord(key_map: KeyMap) -> None:
    mapped = key_map.with_menu(
        [MenuShortcut("first", "Mod+Y"), MenuShortcut("second", "Mod+Y")]
    )
    assert mapped.resolve(Chord.lux("Y")) == MenuFire("first")


def test_literal_cmd_item_binds_on_mac_only() -> None:
    items = [MenuShortcut("quit", "Cmd+Q")]
    mac = KeyLayout.defaults(Platform.MAC).keymap().with_menu(items)
    other = KeyLayout.defaults(Platform.OTHER).keymap().with_menu(items)
    assert mac.resolve(Chord.lux("Q")) == MenuFire("quit")
    assert other.resolve(Chord.lux("Q")) is Unbound.NOTHING


def test_unreadable_item_shortcut_binds_nothing(key_map: KeyMap) -> None:
    mapped = key_map.with_menu([MenuShortcut("odd", "Hyper+X")])
    assert mapped.bindings == key_map.bindings


def test_keys_lists_only_bound_key_names(key_map: KeyMap) -> None:
    assert "Q" in key_map.with_menu([MenuShortcut("pty:new", "Mod+Q")]).keys
    assert "Q" not in key_map.keys


@pytest.mark.parametrize("text", ["A", "Ctrl+C", "Ctrl+Q", "Shift+Return", "Alt+X"])
def test_a_shortcut_without_the_lux_modifier_stays_a_label(
    key_map: KeyMap, text: str
) -> None:
    mapped = key_map.with_menu([MenuShortcut("item", text)])
    assert mapped.bindings == key_map.bindings


def test_mod_return_binds_on_every_platform(key_map: KeyMap) -> None:
    mapped = key_map.with_menu([NEW_TERMINAL])
    assert mapped.resolve(Chord.lux("Return")) == MenuFire("pty:new:shell")


@pytest.mark.parametrize("text", ["Mod+c", "Mod+C", "Mod+v"])
def test_a_reserved_key_stays_a_label_in_any_case(key_map: KeyMap, text: str) -> None:
    mapped = key_map.with_menu([MenuShortcut("copy", text)])
    assert mapped.bindings == key_map.bindings


@pytest.mark.parametrize("text", ["Mod+Space", "Ctrl+Shift+Space"])
@pytest.mark.parametrize("platform", [Platform.OTHER])
def test_nothing_takes_the_chord_that_resumes_a_terminal(
    platform: Platform, text: str
) -> None:
    keys = KeyLayout.defaults(platform).keymap()

    assert keys.with_menu([MenuShortcut("m", text)]).bindings == keys.bindings


@pytest.mark.parametrize(
    ("platform", "text"),
    [(Platform.MAC, "Mod+Space"), (Platform.OTHER, "Mod+Alt+Space")],
)
def test_space_binds_where_it_cannot_resume_a_terminal(
    platform: Platform, text: str
) -> None:
    keys = KeyLayout.defaults(platform).keymap()

    mapped = keys.with_menu([MenuShortcut("m", text)])

    assert MenuFire("m") in mapped.bindings.values()


@pytest.mark.parametrize("number", range(1, 11))
def test_each_digit_goes_to_its_room_and_moves_there(
    key_map: KeyMap, move_modifiers: frozenset[Modifier], number: int
) -> None:
    digit = str(number % 10)
    move = Chord(digit, move_modifiers)

    assert key_map.resolve(Chord.lux(digit)) == SwitchRoom(number)
    assert key_map.resolve(move) == MoveToRoom(number)
