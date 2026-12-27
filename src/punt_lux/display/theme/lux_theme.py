"""LuxTheme -- every colour and size of a theme, with no ImGui import."""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar, Self

from punt_lux.display.theme.palette import Palette, Rgba
from punt_lux.display.tiling.gaps import Gaps
from punt_lux.terminal.colours import TerminalColours
from punt_lux.wire.model.messages.menu import ThemeName, UnknownThemeError

__all__ = ["LuxTheme"]


@dataclass(frozen=True, slots=True)
class LuxTheme:
    """One theme: its colours, its frames' spacing and its terminals' colours.

    Every theme has the same sizes; only the colours differ.
    """

    TILE_BORDER: ClassVar[float] = 2.0
    INPUT_OWNER_MARK: ClassVar[float] = 1.0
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
            terminal=TerminalColours.dark(),
        )

    @classmethod
    def light(cls) -> Self:
        """Return dark on white."""
        return cls(
            name="light",
            title="Light",
            gaps=Gaps.minimal(),
            palette=Palette.light(),
            terminal=TerminalColours.light(),
        )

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

    @property
    def input_owner_mark(self) -> Rgba:
        """The colour of the input owner's mark: the active border's."""
        return self.border_for(is_selected=True)

    def name_for(self, *, is_selected: bool) -> Rgba:
        """Return the colour of a tile's name: full text when selected, else dim."""
        return self.palette.text if is_selected else self.palette.dim
