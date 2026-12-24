"""TerminalColours -- the default colours a theme gives its terminals."""

from __future__ import annotations

from dataclasses import dataclass

from punt_lux.terminal.ffi import Terminal, ffi, handle, lib

__all__ = ["RGB", "TerminalColours"]

type RGB = tuple[int, int, int]


@dataclass(frozen=True, slots=True)
class TerminalColours:
    """Foreground, background, cursor, selection and the 16 named colours.

    These are defaults: a colour a program sets itself (24-bit, the 256-colour
    cube and greys, or an OSC override) is left as the program sent it.
    """

    foreground: RGB
    background: RGB
    cursor: RGB
    selection: RGB
    selection_alpha: int
    ansi: tuple[RGB, ...]  # palette entries 0-15

    def install(self, term: Terminal) -> None:
        """Make these the defaults of ``term``, whatever it holds or is running."""
        raw = handle(term)
        for option, rgb in (
            (lib.GHOSTTY_TERMINAL_OPT_COLOR_FOREGROUND, self.foreground),
            (lib.GHOSTTY_TERMINAL_OPT_COLOR_BACKGROUND, self.background),
            (lib.GHOSTTY_TERMINAL_OPT_COLOR_CURSOR, self.cursor),
        ):
            colour = ffi.new("GhosttyColorRgb*")
            colour.r, colour.g, colour.b = rgb
            lib.ghostty_terminal_set(raw, option, colour)
        palette = ffi.new("GhosttyColorRgb[256]")
        lib.ghostty_terminal_get(
            raw, lib.GHOSTTY_TERMINAL_DATA_COLOR_PALETTE_DEFAULT, palette
        )
        for i, (r, g, b) in enumerate(self.ansi):
            palette[i].r, palette[i].g, palette[i].b = r, g, b
        lib.ghostty_terminal_set(raw, lib.GHOSTTY_TERMINAL_OPT_COLOR_PALETTE, palette)
