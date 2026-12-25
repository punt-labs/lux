"""WornPalette -- the palette in force, for colours ImGui's style has no slot for."""

from __future__ import annotations

from typing import ClassVar, final

from punt_lux.display.theme.palette import Palette

__all__ = ["WornPalette"]


@final
class WornPalette:
    """Hold the palette the window wears, as ImGui holds its style: once.

    ImGui has no colour for success, warning or error, so the renderers that
    draw them ask here.
    """

    _palette: ClassVar[Palette] = Palette.dark()

    @classmethod
    def wear(cls, palette: Palette) -> None:
        """Take on ``palette`` from the next frame."""
        cls._palette = palette

    @classmethod
    def current(cls) -> Palette:
        """Return the palette in force."""
        return cls._palette
