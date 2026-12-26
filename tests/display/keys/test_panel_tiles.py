"""PanelTiles: a Close goes to a focused Keys panel before it reaches a tile."""

from __future__ import annotations

from typing import TYPE_CHECKING

from punt_lux.display.keys.chord import Platform
from punt_lux.display.keys.key_layout import KeyLayout
from punt_lux.display.keys.keys_panel import KeysPanel
from punt_lux.display.keys.keys_table import KeysTable
from punt_lux.display.keys.panel_tiles import PanelTiles
from punt_lux.display.tiling.tile_action import TileAction
from tests.menu_doubles import FakeImGui

if TYPE_CHECKING:
    from punt_lux.display.tiling.tile_action import LayoutAction


class _Tiles:
    """Record the tile actions that reached the tiles."""

    def __init__(self) -> None:
        self.applied: list[LayoutAction] = []

    def apply(self, action: LayoutAction) -> None:
        self.applied.append(action)


def _open_panel() -> tuple[KeysPanel, FakeImGui]:
    listing = KeyLayout.defaults(Platform.OTHER).listing()
    panel, imgui = KeysPanel(KeysTable(listing)), FakeImGui()
    panel.open()
    panel.render(imgui)
    return panel, imgui


def test_a_focused_panel_takes_close_and_the_tile_stays() -> None:
    panel, _ = _open_panel()
    tiles = _Tiles()
    PanelTiles(panel, tiles).apply(TileAction.CLOSE)
    assert not panel.is_open
    assert tiles.applied == []


def test_an_unfocused_panel_leaves_close_to_the_tile_and_stays_open() -> None:
    listing = KeyLayout.defaults(Platform.OTHER).listing()
    panel, imgui = KeysPanel(KeysTable(listing)), FakeImGui()
    panel.open()
    imgui.focus_elsewhere()
    panel.render(imgui)
    tiles = _Tiles()
    PanelTiles(panel, tiles).apply(TileAction.CLOSE)
    assert panel.is_open
    assert tiles.applied == [TileAction.CLOSE]


def test_a_shut_panel_leaves_close_to_the_tile() -> None:
    listing = KeyLayout.defaults(Platform.OTHER).listing()
    panel = KeysPanel(KeysTable(listing))
    tiles = _Tiles()
    PanelTiles(panel, tiles).apply(TileAction.CLOSE)
    assert tiles.applied == [TileAction.CLOSE]


def test_every_other_action_reaches_the_tile_even_when_the_panel_is_focused() -> None:
    panel, _ = _open_panel()
    tiles = _Tiles()
    PanelTiles(panel, tiles).apply(TileAction.TOGGLE_SPLIT)
    assert panel.is_open
    assert tiles.applied == [TileAction.TOGGLE_SPLIT]
