"""PanelTiles -- offers a Close to a panel before the tiles."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, Self, final

from punt_lux.display.tiling.tile_action import TileAction

if TYPE_CHECKING:
    from punt_lux.display.keys.key_dispatch import TileSink
    from punt_lux.display.tiling.tile_action import LayoutAction

__all__ = ["ClosingPanel", "PanelTiles"]


class ClosingPanel(Protocol):
    """A panel that can hold the keyboard and take a Close for itself."""

    @property
    def has_focus(self) -> bool:
        """Return whether the panel reads the keyboard."""
        ...

    def take_close(self) -> bool:
        """Shut and return True if the panel has focus, else say no."""
        ...


@final
class PanelTiles:
    """A tile sink that lets a focused panel take the Close chord.

    The panel answers whether it takes the Close; the tiles get every action it
    does not take, so a Close with the panel unfocused or shut acts on the
    selected tile as before.
    """

    _panel: ClosingPanel
    _tiles: TileSink
    __slots__ = ("_panel", "_tiles")

    def __new__(cls, panel: ClosingPanel, tiles: TileSink) -> Self:
        self = super().__new__(cls)
        self._panel = panel
        self._tiles = tiles
        return self

    def apply(self, action: LayoutAction) -> None:
        """Do what ``action`` asks, unless the panel takes it."""
        if action is TileAction.CLOSE and self._panel.take_close():
            return
        # A focused panel means no frame has focus, so there is none to dock.
        if action is TileAction.DOCK_FRAME and self._panel.has_focus:
            return
        self._tiles.apply(action)
