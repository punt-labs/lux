"""Where one terminal's window sits over its screen and scrollback."""

from __future__ import annotations

from typing import Self, final

from punt_lux.terminal.ffi import Terminal, ffi, handle, lib, scroll_viewport

__all__ = ["Viewport"]


@final
class Viewport:
    """Scroll one terminal's viewport and say where it is."""

    _term: Terminal

    def __new__(cls, term: Terminal) -> Self:
        self = super().__new__(cls)
        self._term = term
        return self

    @property
    def top(self) -> int:
        """Rows of scrollback above the viewport (viewport row + this = screen row)."""
        bar = ffi.new("GhosttyTerminalScrollbar*")
        lib.ghostty_terminal_get(
            handle(self._term), lib.GHOSTTY_TERMINAL_DATA_SCROLLBAR, bar
        )
        return int(bar.offset)

    @property
    def on_alternate_screen(self) -> bool:
        screen = ffi.new("int*")
        lib.ghostty_terminal_get(
            handle(self._term), lib.GHOSTTY_TERMINAL_DATA_ACTIVE_SCREEN, screen
        )
        return bool(screen[0] == lib.GHOSTTY_TERMINAL_SCREEN_ALTERNATE)

    def scroll_by(self, rows: int) -> None:
        scroll_viewport(self._term, lib.GHOSTTY_SCROLL_VIEWPORT_DELTA, rows)

    def follow_output(self) -> None:
        """Return to the live screen if scrolled back."""
        if not self._term.get("viewport_active", "bool"):
            scroll_viewport(self._term, lib.GHOSTTY_SCROLL_VIEWPORT_BOTTOM)
