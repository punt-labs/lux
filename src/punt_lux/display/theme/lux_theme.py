"""LuxTheme -- the named style values of the minimal look, with no ImGui import."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Self

from punt_lux.display.tiling.gaps import Gaps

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
    """Every size and colour of the tiled look; nothing else holds a literal."""

    gaps: Gaps
    border_size: float
    rounding: float
    active_border: Rgba
    inactive_border: Rgba
    chip_background: Rgba
    chip_text: Rgba
    inactive_name: Rgba

    @classmethod
    def minimal(cls) -> Self:
        """Return Omarchy's look: 2 px square borders, bright when selected."""
        return cls(
            gaps=Gaps.minimal(),
            border_size=2.0,
            rounding=0.0,
            active_border=Rgba(0.2, 0.8, 1.0, 0.93),
            inactive_border=Rgba(0.35, 0.35, 0.35, 0.67),
            chip_background=Rgba(0.08, 0.09, 0.11, 1.0),
            chip_text=Rgba(0.85, 0.87, 0.9, 1.0),
            inactive_name=Rgba(0.62, 0.64, 0.68, 1.0),
        )

    def border_for(self, *, is_selected: bool) -> Rgba:
        """Return the border colour of a selected or an unselected tile."""
        return self.active_border if is_selected else self.inactive_border

    def name_for(self, *, is_selected: bool) -> Rgba:
        """Return the colour of a tile's name: the border's when selected, else grey."""
        return self.active_border if is_selected else self.inactive_name
