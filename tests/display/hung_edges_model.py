"""The rule for a frame hung over an edge of the screen, apart from the code.

Written from DES-152 decision 9. A frame counts as hung across, or down, only
while it has passed an edge that way without a break since the user put it there.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, Self, final

if TYPE_CHECKING:
    from punt_lux.wire.model.geometry import Rect

__all__ = ["HungEdgesModel", "Way"]

type Way = Literal["across", "down"]


@final
class HungEdgesModel:
    """Which ways the user has hung one frame over an edge."""

    _hung: set[Way]
    __slots__ = ("_hung",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._hung = set()
        return self

    @staticmethod
    def span(way: Way, rect: Rect) -> tuple[float, float]:
        """Return where ``rect`` starts that way, and its extent."""
        return (rect.x, rect.width) if way == "across" else (rect.y, rect.height)

    @classmethod
    def is_inside(cls, way: Way, frame: Rect, area: Rect) -> bool:
        (at, extent), (start, room) = cls.span(way, frame), cls.span(way, area)
        return start <= at and at + extent <= start + room

    def is_hung(self, way: Way) -> bool:
        return way in self._hung

    def user_put(self, frame: Rect, area: Rect) -> None:
        """The user has let go of the frame here."""
        ways: tuple[Way, ...] = ("across", "down")
        self._hung = {w for w in ways if not self.is_inside(w, frame, area)}

    def layout_gave_back(self) -> None:
        """The layout has put the frame back, which it does wholly on screen."""
        self._hung = set()

    def seen(self, frame: Rect, area: Rect) -> None:
        """Something other than the user has changed the frame or the screen."""
        self._hung = {w for w in self._hung if not self.is_inside(w, frame, area)}
