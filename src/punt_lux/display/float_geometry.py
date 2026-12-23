"""FloatGeometry -- where each frame last floated, for its return from a tile."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.display.tiling.placement import Mode, Placement

if TYPE_CHECKING:
    from collections.abc import Iterable

    from punt_lux.wire.model.geometry import Rect
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["FloatGeometry"]


@final
class FloatGeometry:
    """Remember where and how large each frame was while it floated.

    ImGui keeps a window by name, at the last rect it had. A tile pins the window
    to the tile's rect, so for a frame that painted as a tile, or left the Display
    altogether, that rect is not one it floated at: the frame is *displaced*.
    When a displaced frame floats again the layout puts it back at the rect it
    last painted floating (whether that size came from its content, its
    declaration or the user's hand), or places it afresh if it has none. A frame
    that left keeps its mark for good: one key per departed frame id, which is
    no more than ImGui keeps of its window. Display-local: never sent to the Hub.
    """

    _FLOATING: ClassVar[frozenset[Mode]] = frozenset({Mode.FREE, Mode.FLOATING})
    _TILES: ClassVar[frozenset[Mode]] = frozenset({Mode.TILED, Mode.FULLSCREEN})

    _rects: dict[HubScopedKey, Rect]
    _displaced: set[HubScopedKey]
    __slots__ = ("_displaced", "_rects")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._rects = {}
        self._displaced = set()
        return self

    def remember(self, frame: HubScopedKey, painted: Rect, *, is_open: bool) -> None:
        """Record the rect a floating ``frame`` painted this pass, if it is open.

        A collapsed window is only its title bar; that height is not the frame's
        size, so it is not kept.
        """
        if is_open:
            self._rects[frame] = painted

    def decide(self, frame: HubScopedKey, placement: Placement) -> Placement:
        """Return ``placement``, or the return placement when ``frame`` floats again.

        A frame that paints as a tile or full screen is displaced. The first pass it
        floats again it is put back where it last floated, or at its seed rect if
        it never did; every other pass the layout's placement stands, so the user's
        moves and resizes stick.
        """
        if placement.mode in self._TILES:
            self._displaced.add(frame)
        elif placement.mode in self._FLOATING and frame in self._displaced:
            self._displaced.discard(frame)
            return self._returning(frame, placement)
        return placement

    def _returning(self, frame: HubScopedKey, placement: Placement) -> Placement:
        if (rect := self._rects.get(frame)) is not None:
            return Placement(Mode.RETURNING, rect)
        if placement.mode is Mode.FLOATING:
            return Placement(Mode.RETURNING, placement.rect)
        return Placement(Mode.FREE_AGAIN, placement.rect)

    def keep_only(self, frames: Iterable[HubScopedKey]) -> None:
        """Forget the rect of every frame not in ``frames``, and mark it displaced."""
        keep = set(frames)
        self._displaced |= self._rects.keys() - keep
        self._rects = {k: v for k, v in self._rects.items() if k in keep}
