"""KeysPanel -- the floating window that holds the key listing."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Self, final

from punt_lux.display.keys.panel_window import PanelWindow

if TYPE_CHECKING:
    from punt_lux.display.keys.keys_table import KeysTable

__all__ = ["KeysPanel"]


@final
class KeysPanel:
    """A window the Display draws itself, opened by its chord or from Help.

    Its window lives as any panel's does (:class:`PanelWindow`); what goes inside
    is the table's.
    """

    _table: KeysTable
    _window: PanelWindow
    __slots__ = ("_table", "_window")

    def __new__(cls, table: KeysTable) -> Self:
        self = super().__new__(cls)
        self._table = table
        self._window = PanelWindow("Keyboard shortcuts###keys")
        return self

    @property
    def is_open(self) -> bool:
        """Return whether the panel is showing."""
        return self._window.is_open

    @property
    def has_focus(self) -> bool:
        """Return whether the panel reads the keyboard."""
        return self._window.has_focus

    @property
    def raised_at(self) -> int:
        """Return when the panel was last opened or clicked."""
        return self._window.raised_at

    def open(self) -> None:
        """Show the panel, in front of everything else."""
        self._window.open()

    def toggle(self) -> None:
        """Open the panel when it is shut and shut it when it is open."""
        if self._window.is_open:
            self._window.close()
        else:
            self._window.open()

    def take_close(self) -> bool:
        """Shut the panel and return True if it has focus; else leave it and say no."""
        return self._window.take_close()

    def render(self, imgui: Any) -> None:
        """Draw the panel while it is open; Escape or its close button shuts it."""
        self._window.render(imgui, 0, self._table.paint)
