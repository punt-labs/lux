"""PanelTiles -- offers a Close to the Keys panel before the tiles."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.tiling.tile_action import TileAction

if TYPE_CHECKING:
    from punt_lux.display.keys.key_dispatch import TileSink
    from punt_lux.display.keys.keys_panel import KeysPanel

__all__ = ["PanelTiles"]


@final
class PanelTiles:
    """A tile sink that lets a focused Keys panel take the Close chord.

    The panel answers whether it takes the Close; the tiles get every action it
    does not take, so a Close with the panel unfocused or shut acts on the
    selected tile as before.
    """

    _panel: KeysPanel
    _tiles: TileSink
    __slots__ = ("_panel", "_tiles")

    def __new__(cls, panel: KeysPanel, tiles: TileSink) -> Self:
        self = super().__new__(cls)
        self._panel = panel
        self._tiles = tiles
        return self

    def apply(self, action: TileAction) -> None:
        """Do what ``action`` asks, unless the Keys panel takes it."""
        if action is TileAction.CLOSE and self._panel.take_close():
            return
        self._tiles.apply(action)
