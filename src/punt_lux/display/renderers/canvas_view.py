"""Where a canvas lies on screen and how large one of its pixels is drawn."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from imgui_bundle import ImVec2

from punt_lux.display.theme.scale import Scale

if TYPE_CHECKING:
    from punt_lux.wire.model.elements.draw_values import Point2

__all__ = ["CanvasView"]


@final
class CanvasView:
    """Turn canvas coordinates, designed at scale 1, into screen terms.

    Nothing is rounded to whole pixels: shapes, text positions and click
    targets share one mapping, so targets that share an edge stay touching.
    """

    __slots__ = ("_factor", "_origin")
    _origin: ImVec2
    _factor: float

    def __new__(cls, origin: ImVec2) -> Self:
        self = super().__new__(cls)
        # The caller's vector may be ImGui's live cursor; keep a copy.
        self._origin = ImVec2(origin.x, origin.y)
        self._factor = Scale.factor()
        return self

    @property
    def origin(self) -> ImVec2:
        """Return the canvas's top-left corner on screen."""
        return ImVec2(self._origin.x, self._origin.y)

    def centred_in(self, room: float, width: float) -> CanvasView:
        """Return the view of a canvas ``width`` wide, centred in ``room``.

        A canvas wider than the room keeps its place at the left. The shift is
        whole screen pixels, so it cannot soften a line that was sharp.
        """
        shift = max(0.0, room - self.length(width)) // 2
        return CanvasView(ImVec2(self._origin.x + shift, self._origin.y))

    def at(self, corner: Point2) -> CanvasView:
        """Return the view of a drawing whose top-left corner is ``corner``."""
        return CanvasView(self.point(corner))

    def point(self, at: Point2) -> ImVec2:
        """Return the screen position of a canvas position."""
        return ImVec2(
            self._origin.x + self.length(at.x), self._origin.y + self.length(at.y)
        )

    def length(self, value: float) -> float:
        """Return a canvas distance as a screen distance."""
        return value * self._factor

    def size(self, width: float, height: float) -> ImVec2:
        """Return a canvas extent as a screen extent."""
        return ImVec2(self.length(width), self.length(height))
