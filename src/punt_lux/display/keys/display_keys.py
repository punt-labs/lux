"""DisplayKeys -- the Keys panel and the key dispatch that opens and feeds it."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Self, final

from punt_lux.display.keys.display_commands import DisplayCommands
from punt_lux.display.keys.key_dispatch import KeyDispatch
from punt_lux.display.keys.keys_panel import KeysPanel
from punt_lux.display.keys.keys_table import KeysTable
from punt_lux.display.keys.panel_tiles import PanelTiles

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.keys.key_dispatch import TileSink
    from punt_lux.display.keys.key_layout import KeyLayout
    from punt_lux.display.keys.shortcut_index import HubMenus

__all__ = ["DisplayKeys"]


@final
class DisplayKeys:
    """From one key layout, build the panel that lists it and the dispatch that runs it.

    The panel lists what the layout holds and the dispatch runs what the same
    layout binds, so the two cannot disagree about a chord.
    """

    _layout: KeyLayout
    _toggle_names: Callable[[], None]
    _panel: KeysPanel
    _dispatch: KeyDispatch
    __slots__ = ("_dispatch", "_layout", "_panel", "_toggle_names")

    def __new__(cls, layout: KeyLayout, toggle_names: Callable[[], None]) -> Self:
        self = super().__new__(cls)
        self._layout = layout
        self._toggle_names = toggle_names
        self._panel = KeysPanel(KeysTable(layout.listing()))
        return self

    def open_panel(self) -> None:
        """Show the Keys panel, in front of everything else."""
        self._panel.open()

    def render_panel(self, imgui: Any) -> None:
        """Draw the panel while it is open. Call it after the tiles."""
        self._panel.render(imgui)

    def bind(self, tiles: TileSink, menus: HubMenus) -> None:
        """Wire the key dispatch to the tiles and the Hub menus it acts on."""
        self._dispatch = KeyDispatch.standard(
            keys=self._layout.keymap(),
            tiles=PanelTiles(self._panel, tiles),
            commands=DisplayCommands(
                show_keys=self._panel.toggle, toggle_names=self._toggle_names
            ),
            menus=menus,
        )

    def run(self) -> None:
        """Act on this frame's key presses."""
        self._dispatch.run()
