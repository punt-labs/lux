"""The canvas a drawing is painted on: its size, its fill and where it sits."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Final, Literal, Self

from punt_lux.wire.model.elements.draw_values import Color
from punt_lux.wire.model.elements.patch_field import PatchField

if TYPE_CHECKING:
    from punt_lux.wire.model.elements.draw_region import DrawRegion

__all__ = ["DRAW_ALIGNS", "DrawAlign", "DrawCanvas"]

# Where a drawing sits in a cell wider than itself.
type DrawAlign = Literal["left", "center"]
DRAW_ALIGNS: Final[tuple[DrawAlign, ...]] = ("left", "center")


@dataclass(frozen=True, slots=True)
class DrawCanvas:
    """A canvas in logical pixels; a patch returns a changed copy.

    ``bg_color`` is ``None`` for a canvas with no fill.
    """

    width: int
    height: int
    bg_color: str | None  # no fill is a choice the drawing makes, not a default
    align: DrawAlign

    def __post_init__(self) -> None:
        PatchField("width").as_int(self.width)
        PatchField("height").as_int(self.height)
        if (color := PatchField("bg_color").as_optional_str(self.bg_color)) is not None:
            Color(color)
        PatchField("align").as_choice(self.align, DRAW_ALIGNS)

    def with_width(self, value: object) -> Self:
        """Return this canvas with the width a patch asks for."""
        return replace(self, width=PatchField("width").as_int(value))

    def with_height(self, value: object) -> Self:
        """Return this canvas with the height a patch asks for."""
        return replace(self, height=PatchField("height").as_int(value))

    def with_bg_color(self, value: object) -> Self:
        """Return this canvas with the fill a patch asks for; ``None`` clears it."""
        return replace(self, bg_color=PatchField("bg_color").as_optional_str(value))

    def with_align(self, value: object) -> Self:
        """Return this canvas placed as a patch asks."""
        return replace(self, align=PatchField("align").as_choice(value, DRAW_ALIGNS))

    def holds(self, region: DrawRegion) -> bool:
        """Return whether ``region`` lies wholly on the canvas."""
        return region.fits(self.width, self.height)
