"""KeymapFile: the user's keymap.toml and its refusals in the Display error list."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from punt_lux.display.display_log import DisplayLog
from punt_lux.display.keys.chord import Chord, Platform
from punt_lux.display.keys.key_map import MenuFire, MenuShortcut, Unbound
from punt_lux.display.keys.keymap_file import KeymapFile
from punt_lux.display.tiling.tile_action import TileAction
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.session_callback import MenuLeaf
from tests.menu_doubles import callback_leaf_id

if TYPE_CHECKING:
    from pathlib import Path

    from punt_lux.display.keys.key_layout import KeyLayout
    from punt_lux.display.keys.key_map import KeyMap

NEW_TERMINAL_ITEM = "New terminal##hub"


@pytest.fixture
def log() -> DisplayLog:
    return DisplayLog()


def _errors(log: DisplayLog) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = log.report("errors")["errors"]
    return entries


def _layout(tmp_path: Path, text: str, log: DisplayLog) -> KeyLayout:
    path = tmp_path / "keymap.toml"
    path.write_text(text, encoding="utf-8")
    return KeymapFile(path).layout(Platform.OTHER, log.record_error)


def _keymap(tmp_path: Path, text: str, log: DisplayLog) -> KeyMap:
    return _layout(tmp_path, text, log).keymap()


def test_a_missing_file_leaves_the_defaults_and_reports_nothing(
    tmp_path: Path, log: DisplayLog
) -> None:
    file = KeymapFile(tmp_path / "keymap.toml")
    keymap = file.layout(Platform.OTHER, log.record_error).keymap()
    assert keymap.resolve(Chord.lux("W")) is TileAction.CLOSE
    assert _errors(log) == []


def test_a_rebound_chord_works_and_the_old_one_stops(
    tmp_path: Path, log: DisplayLog
) -> None:
    keymap = _keymap(tmp_path, '[keys]\nclose = "Mod+Q"\n', log)
    assert keymap.resolve(Chord.lux("Q")) is TileAction.CLOSE
    assert keymap.resolve(Chord.lux("W")) is Unbound.NOTHING
    assert _errors(log) == []


def test_a_duplicate_chord_is_reported_and_the_default_stays(
    tmp_path: Path, log: DisplayLog
) -> None:
    keymap = _keymap(tmp_path, '[keys]\nclose = "Mod+T"\n', log)
    assert keymap.resolve(Chord.lux("W")) is TileAction.CLOSE
    assert keymap.resolve(Chord.lux("T")) is TileAction.TOGGLE_FLOAT
    [entry] = _errors(log)
    severity, message, context = entry["severity"], entry["message"], entry["context"]
    assert severity == "warning"
    assert "close" in message
    assert "toggle-float" in message
    assert context == str(tmp_path / "keymap.toml")


def test_an_unknown_name_is_reported(tmp_path: Path, log: DisplayLog) -> None:
    _keymap(tmp_path, '[keys]\nteleport = "Mod+K"\n', log)
    [entry] = _errors(log)
    message = entry["message"]
    assert "teleport" in message


def test_an_unknown_section_is_reported(tmp_path: Path, log: DisplayLog) -> None:
    keymap = _keymap(tmp_path, '[chords]\nclose = "Mod+Q"\n', log)
    assert keymap.resolve(Chord.lux("W")) is TileAction.CLOSE
    [entry] = _errors(log)
    message = entry["message"]
    assert "chords" in message


def test_a_file_that_is_not_toml_is_reported_and_the_defaults_stay(
    tmp_path: Path, log: DisplayLog
) -> None:
    keymap = _keymap(tmp_path, "[keys\nclose = ", log)
    assert keymap.resolve(Chord.lux("W")) is TileAction.CLOSE
    assert len(_errors(log)) == 1


def test_keys_that_is_not_a_table_is_reported(tmp_path: Path, log: DisplayLog) -> None:
    keymap = _keymap(tmp_path, 'keys = "Mod+Q"\n', log)
    assert keymap.resolve(Chord.lux("W")) is TileAction.CLOSE
    assert len(_errors(log)) == 1


def test_new_terminal_moves_the_hub_item_to_the_new_chord(
    tmp_path: Path, log: DisplayLog
) -> None:
    layout = _layout(tmp_path, '[keys]\nnew-terminal = "Mod+Y"\n', log)
    sent = callback_leaf_id("terminal")
    shown = layout.hub_chords().shortcut_for(sent, "Mod+Return")
    bound = layout.keymap().with_menu([MenuShortcut(NEW_TERMINAL_ITEM, shown)])
    assert bound.resolve(Chord.lux("Y")) == MenuFire(NEW_TERMINAL_ITEM)
    assert bound.resolve(Chord.lux("Return")) is Unbound.NOTHING


def test_another_hub_item_keeps_the_shortcut_it_declared(
    tmp_path: Path, log: DisplayLog
) -> None:
    layout = _layout(tmp_path, '[keys]\nnew-terminal = "Mod+Y"\n', log)
    sent = callback_leaf_id("notes")
    assert layout.hub_chords().shortcut_for(sent, "Mod+N") == "Mod+N"


def test_an_agent_menu_item_called_terminal_keeps_its_shortcut(
    tmp_path: Path, log: DisplayLog
) -> None:
    layout = _layout(tmp_path, '[keys]\nnew-terminal = "Mod+Y"\n', log)
    sent = MenuLeaf("menu", ConnectionId("agent"), "terminal").wire_id
    assert layout.hub_chords().shortcut_for(sent, "Mod+L") == "Mod+L"


def test_the_keys_panel_lists_the_chord_that_works(
    tmp_path: Path, log: DisplayLog
) -> None:
    layout = _layout(tmp_path, '[keys]\nclose = "Mod+Q"\n', log)
    shown = {e.label: e.chord for g in layout.listing() for e in g.entries}
    assert shown["Close Frame"] == "Ctrl+Shift+Q"
    assert shown["Float / Tile Frame"] == "Ctrl+Shift+T"
    assert layout.keymap().resolve(Chord.lux("Q")) is TileAction.CLOSE
