"""LuxTheme -- every colour and size of a theme, with no ImGui import."""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar, Self

from punt_lux.display.theme.palette import Palette, Rgba
from punt_lux.display.theme.terminal_colours import TerminalColours
from punt_lux.display.tiling.gaps import Gaps
from punt_lux.wire.model.messages.menu import ThemeName, UnknownThemeError

__all__ = ["LuxTheme"]


@dataclass(frozen=True, slots=True)
class LuxTheme:
    """One theme: its colours, its frames' spacing and its terminals' colours.

    Every theme has the same sizes; only the colours differ.
    """

    TILE_BORDER: ClassVar[float] = 2.0
    FRAME_BORDER: ClassVar[float] = 1.0  # floating frames, chips and menus
    BAR_HEIGHT: ClassVar[float] = 30.0  # menu bar and dock bar

    name: ThemeName
    title: str
    gaps: Gaps
    palette: Palette
    terminal: TerminalColours

    @classmethod
    def dark(cls) -> Self:
        """Return the default: light on dark."""
        return cls(
            name="dark",
            title="Dark",
            gaps=Gaps.minimal(),
            palette=Palette.dark(),
            terminal=TerminalColours(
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
            ),
        )  # fmt: skip

    @classmethod
    def light(cls) -> Self:
        """Return dark on white."""
        return cls(
            name="light",
            title="Light",
            gaps=Gaps.minimal(),
            palette=Palette.light(),
            terminal=TerminalColours(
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
            ),
        )  # fmt: skip

    @classmethod
    def offered(cls) -> tuple[Self, ...]:
        """Return the themes there are, the default first."""
        return (cls.dark(), cls.light())

    @classmethod
    def named(cls, name: str) -> Self:
        """Return the theme called ``name``.

        Raises:
            UnknownThemeError: ``name`` is not one of the themes.
        """
        for theme in cls.offered():
            if theme.name == name:
                return theme
        raise UnknownThemeError.refusing(name)

    def border_for(self, *, is_selected: bool) -> Rgba:
        """Return the border colour of a selected or an unselected frame."""
        return self.palette.border_for(is_selected=is_selected)

    def name_for(self, *, is_selected: bool) -> Rgba:
        """Return the colour of a tile's name: full text when selected, else dim."""
        return self.palette.text if is_selected else self.palette.dim
