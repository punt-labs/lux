"""LookDot -- the one dot that says something waits to be looked at.

``imgui`` is typed ``Any``: imgui_bundle ships no type stubs.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar, Self, final

from imgui_bundle import ImVec2

from punt_lux.display.theme.scale import Scale
from punt_lux.display.theme.worn_palette import WornPalette

if TYPE_CHECKING:
    from punt_lux.display.theme.palette import Rgba

__all__ = ["LookDot"]


@final
class LookDot:
    """Paint the dot, the same size and colour on every place that carries it."""

    _DIAMETER: ClassVar[float] = 6.0

    _imgui: Any  # the caller's imgui module
    _ink: Rgba
    __slots__ = ("_imgui", "_ink")

    def __new__(cls, imgui: Any) -> Self:
        self = super().__new__(cls)
        self._imgui = imgui
        self._ink = WornPalette.current().text
        return self

    @classmethod
    def inked(cls, imgui: Any, ink: Rgba) -> Self:
        """Return a dot in ``ink``, for a place filled so text would not show."""
        self = cls(imgui)
        self._ink = ink
        return self

    @classmethod
    def radius(cls) -> float:
        """Return the dot's radius at the worn scale."""
        return Scale.px(cls._DIAMETER) * 0.5

    def paint(self, draw: Any, x: float, y: float) -> None:
        """Draw the dot centred on ``x``, ``y``."""
        imgui = self._imgui
        colour = imgui.get_color_u32(imgui.ImVec4(*self._ink.as_tuple()))
        draw.add_circle_filled(ImVec2(x, y), self.radius(), colour)
