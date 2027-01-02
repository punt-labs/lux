"""DisplayKeys -- the Display's panels and the key dispatch that opens them."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol, Self, final

from punt_lux.display.keys.display_command import DisplayCommand
from punt_lux.display.keys.display_commands import DisplayCommands
from punt_lux.display.keys.key_dispatch import KeyDispatch, TileSink
from punt_lux.display.keys.key_order import KeyOrder
from punt_lux.display.keys.keys_panel import KeysPanel
from punt_lux.display.keys.keys_table import KeysTable
from punt_lux.display.keys.panel_tiles import ClosingPanel, PanelTiles
from punt_lux.display.keys.shortcut_index import HubMenus
from punt_lux.display.keys.terminal_quiet import TerminalQuiet
from punt_lux.display.picker.terminal_picker import (
    SelectedFrame,
    TerminalMenus,
    TerminalPicker,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.keys.key_layout import KeyLayout
    from punt_lux.display.keys.naming import NameEntry
    from punt_lux.display.menus.wire import WireMenu

__all__ = ["DisplayKeys", "DisplayMenus", "DisplayTiles"]


class DisplayTiles(TileSink, SelectedFrame, Protocol):
    """The tiles: what a key acts on, and which frame is selected."""

    def undock_last(self) -> None:
        """Bring back the frame docked latest."""
        ...

    @property
    def editing(self) -> NameEntry:
        """Return the name fields, as keys read and give them up."""
        ...


class DisplayMenus(HubMenus, TerminalMenus, Protocol):
    """The Hubs' menus, as the key dispatch and the terminal panel read them."""

    @property
    def callback_menus(self) -> tuple[WireMenu, ...]:
        """Return the composed tree, the same tuple until a Hub changes it."""
        ...


class DisplayPanel(ClosingPanel, Protocol):
    """A window the Display draws itself, raised as it is drawn."""

    @property
    def raised_at(self) -> int:
        """Return when the panel was last opened or clicked; higher is later."""
        ...

    def render(self, imgui: Any) -> None:
        """Draw the panel while it is open."""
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
    _performance: DisplayPanel
    _connections: DisplayPanel
    _dispatch: KeyDispatch
    _quiet: TerminalQuiet
    __slots__ = (
        "_connections",
        "_dispatch",
        "_layout",
        "_panel",
        "_performance",
        "_picker",
        "_quiet",
        "_toggle_names",
    )

    def __new__(
        cls,
        layout: KeyLayout,
        toggle_names: Callable[[], None],
        performance: DisplayPanel,
    ) -> Self:
        self = super().__new__(cls)
        self._layout = layout
        self._toggle_names = toggle_names
        self._performance = performance
        self._panel = KeysPanel(KeysTable(layout.listing()))
        return self

    @staticmethod
    def watch_window() -> None:
        """Keep each key press with its modifiers. Call it once the window is up."""
        KeyOrder.watch_window()

    def open_panel(self) -> None:
        """Show the Keys panel, in front of everything else."""
        self._panel.open()

    @property
    def panel_has_focus(self) -> bool:
        """Return whether a panel read the keyboard when last drawn."""
        return any(panel.has_focus for panel in self._panels())

    def _panels(self) -> tuple[DisplayPanel, ...]:
        return self._performance, self._panel, self._picker, self._connections

    def render_panel(self, imgui: Any) -> None:
        """Draw the panels while they are open. Call it after the tiles.

        The one opened or clicked last is drawn last, so it is in front.
        """
        for panel in sorted(self._panels(), key=lambda p: p.raised_at):
            panel.render(imgui)

    def bind(
        self, tiles: DisplayTiles, menus: DisplayMenus, connections: DisplayPanel
    ) -> None:
        """Wire the key dispatch to the tiles and the Hub menus it acts on."""
        self._picker = TerminalPicker(menus, tiles)
        self._connections = connections
        self._quiet = TerminalQuiet(
            self._picker, tiles.editing, (self._panel, self._performance, connections)
        )
        behind = PanelTiles(connections, PanelTiles(self._performance, tiles))
        self._dispatch = KeyDispatch.standard(
            keys=self._layout.keymap(),
            tiles=PanelTiles(self._picker, PanelTiles(self._panel, behind)),
            commands=DisplayCommands(
                {
                    DisplayCommand.PICK_TERMINAL: self._picker.toggle,
                    DisplayCommand.SHOW_KEYS: self._panel.toggle,
                    DisplayCommand.TOGGLE_NAMES: self._toggle_names,
                    DisplayCommand.UNDOCK_FRAME: tiles.undock_last,
                }
            ),
            menus=menus,
            naming=tiles.editing,
        )

    def run(self) -> None:
        """Act on this frame's key presses."""
        self._dispatch.run()
        self._quiet.run()
