"""DisplayKeys -- the Display's panels and the key dispatch that opens them."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol, Self, final

from punt_lux.display.keys.display_command import DisplayCommand
from punt_lux.display.keys.display_commands import DisplayCommands
from punt_lux.display.keys.key_claims import KeyClaims
from punt_lux.display.keys.key_dispatch import KeyDispatch, TileSink
from punt_lux.display.keys.key_drain import KeyDrain
from punt_lux.display.keys.keys_panel import KeysPanel
from punt_lux.display.keys.keys_table import KeysTable
from punt_lux.display.keys.panel_tiles import PanelTiles
from punt_lux.display.keys.shortcut_index import HubMenus
from punt_lux.display.picker.terminal_picker import (
    SelectedFrame,
    TerminalMenus,
    TerminalPicker,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.keys.key_layout import KeyLayout
    from punt_lux.display.menus.wire import WireMenu

__all__ = ["DisplayKeys", "DisplayMenus", "DisplayTiles"]


class DisplayTiles(TileSink, SelectedFrame, Protocol):
    """The tiles: what a key acts on, and which frame is selected."""


class DisplayMenus(HubMenus, TerminalMenus, Protocol):
    """The Hubs' menus, as the key dispatch and the terminal panel read them."""

    @property
    def callback_menus(self) -> tuple[WireMenu, ...]:
        """Return the composed tree, the same tuple until a Hub changes it."""
        ...


@final
class DisplayKeys:
    """From one key layout, build the panel that lists it and the dispatch that runs it.

    The panel lists what the layout holds and the dispatch runs what the same
    layout binds, so the two cannot disagree about a chord.
    """

    _layout: KeyLayout
    _toggle_names: Callable[[], None]
    _panel: KeysPanel
    _picker: TerminalPicker
    _dispatch: KeyDispatch
    _drain: KeyDrain
    __slots__ = ("_dispatch", "_drain", "_layout", "_panel", "_picker", "_toggle_names")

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
        """Draw the panels while they are open. Call it after the tiles."""
        self._panel.render(imgui)
        self._picker.render(imgui)

    def bind(self, tiles: DisplayTiles, menus: DisplayMenus) -> None:
        """Wire the key dispatch to the tiles and the Hub menus it acts on."""
        self._picker = TerminalPicker(menus, tiles)
        self._drain = KeyDrain(self._picker, KeyClaims.shared())
        self._dispatch = KeyDispatch.standard(
            keys=self._layout.keymap(),
            tiles=PanelTiles(self._picker, PanelTiles(self._panel, tiles)),
            commands=DisplayCommands(
                {
                    DisplayCommand.PICK_TERMINAL: self._pick_terminal,
                    DisplayCommand.SHOW_KEYS: self._panel.toggle,
                    DisplayCommand.TOGGLE_NAMES: self._toggle_names,
                }
            ),
            menus=menus,
        )

    def _pick_terminal(self) -> None:
        """Toggle the panel; its chord reaches no terminal, opened or not."""
        self._picker.toggle()
        self._drain.take()

    def run(self) -> None:
        """Act on this frame's key presses."""
        self._dispatch.run()
        self._drain.run()
