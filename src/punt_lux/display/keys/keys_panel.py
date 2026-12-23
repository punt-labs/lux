"""KeysPanel -- the floating window that holds the key listing."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar, Self, final

if TYPE_CHECKING:
    from punt_lux.display.keys.keys_table import KeysTable

__all__ = ["KeysPanel"]


@final
class KeysPanel:
    """A window the Display draws itself, opened by its chord or from Help.

    It owns the window's life: open, toggle, close, centring when it appears,
    focus, and the keys that shut it. What goes inside is the table's. It floats
    above the tiles, is as large as its rows, takes no tile, and never touches
    which tile is selected.

    Three keys shut it: the chord again, Escape while it has focus, and Close
    while it has focus. A panel without focus leaves both Escape and Close to the
    tile that has it, so a terminal running vim keeps its Escape.

    ``imgui`` is typed ``Any``: imgui_bundle ships no type stubs.
    """

    _CENTRING_FRAMES: ClassVar[int] = 3
    _table: KeysTable
    _open: bool
    _focused: bool
    _centring: int
    __slots__ = ("_centring", "_focused", "_open", "_table")

    def __new__(cls, table: KeysTable) -> Self:
        self = super().__new__(cls)
        self._table = table
        self._open = False
        self._focused = False
        self._centring = 0
        return self

    @property
    def is_open(self) -> bool:
        """Return whether the panel is showing."""
        return self._open

    def open(self) -> None:
        """Show the panel, in front of everything else."""
        self._open = True
        self._centring = self._CENTRING_FRAMES

    def toggle(self) -> None:
        """Open the panel when it is shut and shut it when it is open."""
        if self._open:
            self._close()
        else:
            self.open()

    def take_close(self) -> bool:
        """Shut the panel and return True if it has focus; else leave it and say no."""
        if self._open and self._focused:
            self._close()
            return True
        return False

    def render(self, imgui: Any) -> None:
        """Draw the panel while it is open; Escape or its close button shuts it."""
        if not self._open:
            return
        self._centre(imgui)
        wants_open = True  # ImGui writes the close button's answer back
        _, still_open = imgui.begin("Keys###keys", wants_open, self._flags(imgui))
        try:
            # A click on a tile raises the tile over the panel; the panel takes
            # its place back, as the frame chip does, without taking focus.
            imgui.internal.bring_window_to_display_front(
                imgui.internal.get_current_window()
            )
            self._focused = bool(imgui.is_window_focused())
            if not still_open or self._escaped(imgui):
                self._close()
                return
            self._table.paint(imgui)
        finally:
            imgui.end()  # a raising draw must not leave the window stack unbalanced

    def _close(self) -> None:
        self._open = False
        self._focused = False

    def _escaped(self, imgui: Any) -> bool:
        """Report Escape pressed while this window has focus."""
        return self._focused and bool(imgui.is_key_pressed(imgui.Key.escape))

    def _centre(self, imgui: Any) -> None:
        """Bring the window to the front and keep it centred while it settles.

        ImGui hangs a window from its pivot by the size it had last frame, which
        is none at all on the frame the window appears, so the request is repeated
        for a few frames. After that the window is the user's to move.
        """
        if not self._centring:
            return
        self._centring -= 1
        imgui.set_next_window_focus()
        view = imgui.get_main_viewport()
        centre = (view.pos.x + view.size.x / 2, view.pos.y + view.size.y / 2)
        imgui.set_next_window_pos(centre, imgui.Cond_.always.value, (0.5, 0.5))

    @staticmethod
    def _flags(imgui: Any) -> int:
        flags = imgui.WindowFlags_
        return int(flags.no_collapse.value | flags.always_auto_resize.value)
