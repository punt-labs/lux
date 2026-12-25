"""TerminalColours -- the default colours each theme gives its terminals."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Self

from punt_lux.kernel.first_report import FirstReport
from punt_lux.terminal.ffi import Terminal, ffi, handle, lib
from punt_lux.wire.model.messages.menu import ThemeName

__all__ = ["RGB", "TerminalColours"]

type RGB = tuple[int, int, int]


logger = logging.getLogger(__name__)
_first = FirstReport(logger)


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

    @classmethod
    def dark(cls) -> Self:
        """Return light on dark."""
        return cls(
            foreground=(0xEC, 0xEC, 0xEC),
            background=(0x16, 0x16, 0x16),
            cursor=(0xEC, 0xEC, 0xEC),
            selection=(90, 120, 200),
            selection_alpha=0x90,
            ansi=(
                (0x26, 0x26, 0x26), (0xFF, 0x8A, 0x80), (0x7F, 0xD1, 0x8C),
                (0xE0, 0xB1, 0x5A), (0x8A, 0xB4, 0xF8), (0xD7, 0x9B, 0xE0),
                (0x6F, 0xCB, 0xD1), (0xCC, 0xCC, 0xCC), (0x9C, 0x9C, 0x9C),
                (0xFF, 0xAB, 0xA3), (0xA2, 0xE4, 0xAD), (0xF0, 0xCB, 0x85),
                (0xAE, 0xCB, 0xFA), (0xE8, 0xBD, 0xEF), (0x9B, 0xE2, 0xE6),
                (0xFF, 0xFF, 0xFF),
            ),
        )  # fmt: skip

    @classmethod
    def light(cls) -> Self:
        """Return dark on white."""
        return cls(
            foreground=(0x11, 0x11, 0x11),
            background=(0xFF, 0xFF, 0xFF),
            cursor=(0x11, 0x11, 0x11),
            selection=(90, 140, 230),
            selection_alpha=0x58,
            ansi=(
                (0x26, 0x26, 0x26), (0xB3, 0x26, 0x1E), (0x1A, 0x7F, 0x37),
                (0x8A, 0x5A, 0x00), (0x0B, 0x57, 0xD0), (0x8E, 0x24, 0x8E),
                (0x00, 0x69, 0x6F), (0xD0, 0xD0, 0xD0), (0x55, 0x55, 0x55),
                (0xC8, 0x10, 0x2E), (0x14, 0x75, 0x23), (0x83, 0x5F, 0x00),
                (0x2B, 0x57, 0xE0), (0xA5, 0x2E, 0xA5), (0x00, 0x73, 0x7A),
                (0xF2, 0xF2, 0xF2),
            ),
        )  # fmt: skip

    @classmethod
    def named(cls, name: ThemeName) -> Self:
        """Return the colours of the theme called ``name``."""
        return cls.dark() if name == "dark" else cls.light()

    def reports(self) -> bytes:
        """Return the OSC 10 and 11 reports of the foreground and background.

        They end with BEL: a shell that reads them by mistake is left at a
        fresh prompt, not a continuation one.
        """
        pairs = ((10, self.foreground), (11, self.background))
        return "".join(
            f"\x1b]{number};rgb:{r:02x}{r:02x}/{g:02x}{g:02x}/{b:02x}{b:02x}\x07"
            for number, (r, g, b) in pairs
        ).encode()

    def install(self, term: Terminal) -> bool:
        """Make these the defaults of ``term``, whatever it holds or is running.

        Returns:
            False if the terminal library refused, which is logged; some of the
            colours may then be installed.
        """
        raw = handle(term)
        for option, rgb in (
            (lib.GHOSTTY_TERMINAL_OPT_COLOR_FOREGROUND, self.foreground),
            (lib.GHOSTTY_TERMINAL_OPT_COLOR_BACKGROUND, self.background),
            (lib.GHOSTTY_TERMINAL_OPT_COLOR_CURSOR, self.cursor),
        ):
            colour = ffi.new("GhosttyColorRgb*")
            colour.r, colour.g, colour.b = rgb
            if result := lib.ghostty_terminal_set(raw, option, colour):
                return self._refused(result)
        palette = ffi.new("GhosttyColorRgb[256]")
        if result := lib.ghostty_terminal_get(
            raw, lib.GHOSTTY_TERMINAL_DATA_COLOR_PALETTE_DEFAULT, palette
        ):
            return self._refused(result)  # an unread palette is all black
        for i, (r, g, b) in enumerate(self.ansi):
            palette[i].r, palette[i].g, palette[i].b = r, g, b
        if result := lib.ghostty_terminal_set(
            raw, lib.GHOSTTY_TERMINAL_OPT_COLOR_PALETTE, palette
        ):
            return self._refused(result)
        return True

    @staticmethod
    def _refused(result: int) -> bool:
        _first.report(result, "terminal colours refused: Ghostty result %d", result)
        return False
