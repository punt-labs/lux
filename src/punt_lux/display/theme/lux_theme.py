"""LuxTheme -- every colour and size of a theme, with no ImGui import."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Self

from punt_lux.display.theme.terminal_colours import TerminalColours
from punt_lux.display.tiling.gaps import Gaps
from punt_lux.wire.model.messages.menu import ThemeName, UnknownThemeError

__all__ = ["LuxTheme", "Rgba"]


@dataclass(frozen=True, slots=True)
class Rgba:
    """A colour as four floats in 0..1."""

    red: float
    green: float
    blue: float
    alpha: float

    def as_tuple(self) -> tuple[float, float, float, float]:
        """Return the colour in the order ImGui takes it."""
        return (self.red, self.green, self.blue, self.alpha)


@dataclass(frozen=True, slots=True)
class LuxTheme:
    """One theme: its frames' sizes and colours and its terminals' colours.

    ``name`` is also the name of the HelloImGui theme that colours the widgets.
    """

    name: ThemeName
    title: str
    gaps: Gaps
    border_size: float
    rounding: float
    active_border: Rgba
    inactive_border: Rgba
    chip_background: Rgba
    chip_text: Rgba
    inactive_name: Rgba
    terminal: TerminalColours

    @classmethod
    def black_is_black(cls) -> Self:
        """Return the default: light on black, Omarchy's square bright borders."""
        return cls(
            name="black_is_black",
            title="Black is Black",
            gaps=Gaps.minimal(),
            border_size=2.0,
            rounding=0.0,
            active_border=Rgba(0.2, 0.8, 1.0, 0.93),
            inactive_border=Rgba(0.35, 0.35, 0.35, 0.67),
            chip_background=Rgba(0.08, 0.09, 0.11, 1.0),
            chip_text=Rgba(0.85, 0.87, 0.9, 1.0),
            inactive_name=Rgba(0.62, 0.64, 0.68, 1.0),
            terminal=TerminalColours(
                foreground=(0xE6, 0xE6, 0xE6),
                background=(0x00, 0x00, 0x00),
                cursor=(0xE6, 0xE6, 0xE6),
                selection=(90, 120, 200),
                selection_alpha=0x90,
                ansi=(
                    (0x26, 0x26, 0x26), (0xE5, 0x53, 0x4B), (0x3F, 0xC3, 0x4A),
                    (0xC8, 0xB5, 0x2E), (0x5C, 0x8F, 0xFF), (0xD6, 0x66, 0xD6),
                    (0x34, 0xBC, 0xC8), (0xCC, 0xCC, 0xCC), (0x91, 0x91, 0x91),
                    (0xFF, 0x7B, 0x72), (0x56, 0xE3, 0x64), (0xF2, 0xE3, 0x5C),
                    (0x85, 0xAD, 0xFF), (0xFF, 0x8C, 0xFF), (0x5C, 0xE8, 0xF0),
                    (0xFF, 0xFF, 0xFF),
                ),
            ),
        )  # fmt: skip

    @classmethod
    def white_is_white(cls) -> Self:
        """Return dark on white, with a border blue deep enough to read on it."""
        return cls(
            name="white_is_white",
            title="White is White",
            gaps=Gaps.minimal(),
            border_size=2.0,
            rounding=0.0,
            active_border=Rgba(0.0, 0.38, 0.75, 1.0),
            inactive_border=Rgba(0.62, 0.62, 0.62, 1.0),
            chip_background=Rgba(0.93, 0.94, 0.96, 1.0),
            chip_text=Rgba(0.1, 0.11, 0.13, 1.0),
            inactive_name=Rgba(0.36, 0.38, 0.42, 1.0),
            terminal=TerminalColours(
                foreground=(0x1A, 0x1A, 0x1A),
                background=(0xFF, 0xFF, 0xFF),
                cursor=(0x1A, 0x1A, 0x1A),
                selection=(90, 140, 230),
                selection_alpha=0x58,
                ansi=(
                    (0x26, 0x26, 0x26), (0xB3, 0x26, 0x1E), (0x11, 0x6B, 0x1E),
                    (0x7A, 0x59, 0x00), (0x1F, 0x45, 0xC4), (0x8E, 0x24, 0x8E),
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
        return (cls.black_is_black(), cls.white_is_white())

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
        """Return the border colour of a selected or an unselected tile."""
        return self.active_border if is_selected else self.inactive_border

    def name_for(self, *, is_selected: bool) -> Rgba:
        """Return the colour of a tile's name: the border's when selected, else grey."""
        return self.active_border if is_selected else self.inactive_name
