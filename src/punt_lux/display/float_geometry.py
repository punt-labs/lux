"""FloatGeometry -- where each frame last floated, for its return from a tile."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar, Self, final

from punt_lux.display.tiling.place_key import PlaceKey
from punt_lux.display.tiling.placement import Mode, Placement
from punt_lux.wire.model.geometry import Rect

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Mapping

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
    that is lost keeps its rect for its return; only a closed one gives it up.
    Display-local: never sent to the Hub.
    """

    _FLOATING: ClassVar[frozenset[Mode]] = frozenset({Mode.FREE, Mode.FLOATING})
    _TILES: ClassVar[frozenset[Mode]] = frozenset({Mode.TILED, Mode.FULLSCREEN})
    _STEP: ClassVar[float] = 30.0  # across and down, from a place that is taken
    _LIMIT: ClassVar[int] = 128  # rects kept; the longest untouched goes first

    _rects: dict[PlaceKey, Rect]
    _displaced: set[PlaceKey]
    _held: dict[PlaceKey, Rect]  # where a frame is shown while its own rect cannot fit
    _region: Rect  # where a returning frame must lie; empty until known
    _anew: set[PlaceKey]  # frames that open as new, their rects kept until then
    __slots__ = ("_anew", "_displaced", "_held", "_rects", "_region")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._rects = {}
        self._displaced = set()
        self._held = {}
        self._region = Rect(0.0, 0.0, 0.0, 0.0)
        self._anew = set()
        return self

    def fit(self, region: Rect) -> None:
        """Hold returning frames inside region, between the two bars."""
        self._region = region

    @property
    def rects(self) -> dict[PlaceKey, Rect]:
        """Return each frame's last floating rect."""
        return dict(self._rects)

    def restore(
        self,
        rects: Mapping[PlaceKey, Rect],
        *,
        opening_anew: Collection[PlaceKey] = (),
    ) -> None:
        """Take saved rects; each frame returns to its own when it floats.

        Args:
            rects: Where each frame last floated.
            opening_anew: Frames that open as new instead, wherever ImGui had them.
                Each keeps its rect until then, so a save before it is shown
                again still tells which frames these are.
        """
        self._rects = dict(rects)
        self._anew = set(opening_anew)
        self._displaced = set(rects)
        self._held = {}

    def forget(self, frame: HubScopedKey) -> None:
        """Give up the rect of ``frame``: it was closed.

        It stays displaced, so it opens as new, not where ImGui last had it.
        """
        self._rects.pop(PlaceKey.of(frame), None)
        self._held.pop(PlaceKey.of(frame), None)
        self._anew.discard(PlaceKey.of(frame))
        self._displaced.add(PlaceKey.of(frame))

    def remember(self, frame: HubScopedKey, painted: Rect, *, is_open: bool) -> None:
        """Record the rect a floating ``frame`` painted this pass, if it is open.

        A collapsed window is only its title bar; that height is not the frame's
        size, so it is not kept.
        """
        if not is_open:
            return
        place = PlaceKey.of(frame)
        if self._held.get(place) == painted:
            return  # still where it was put to fit; its own rect stands
        self._held.pop(place, None)
        if self._rects.get(place) != painted:
            self._rects.pop(place, None)  # newest last
            self._rects[place] = painted
        while len(self._rects) > self._LIMIT:
            del self._rects[next(iter(self._rects))]

    def remember_painted(
        self, frame: HubScopedKey, imgui: Any, *, is_open: bool
    ) -> None:
        """Remember the window being painted now as where ``frame`` floats.

        Call between the frame's ``begin`` and ``end``, after ``decide`` has run
        for the pass. A displaced frame is skipped: ``decide`` displaces one
        placed as a tile, whose rect is the layout's, not the frame's own.
        """
        if PlaceKey.of(frame) in self._displaced:
            return
        pos, size = imgui.get_window_pos(), imgui.get_window_size()
        self.remember(frame, Rect(pos.x, pos.y, size.x, size.y), is_open=is_open)

    def decide(self, frame: HubScopedKey, placement: Placement) -> Placement:
        """Return ``placement``, or the return placement when ``frame`` floats again.

        A frame that paints as a tile or full screen is displaced. The first pass it
        floats again it is put back where it last floated, or at its seed rect if
        it never did; every other pass the layout's placement stands, so the user's
        moves and resizes stick.
        """
        place = PlaceKey.of(frame)
        if placement.mode in self._TILES:
            self._displaced.add(place)
            self._held.pop(place, None)
        elif placement.mode in self._FLOATING and place in self._displaced:
            self._displaced.discard(place)
            return self._returning(place, placement)
        elif placement.mode in self._FLOATING and place in self._held:
            return self._refitted(place, placement)
        return placement

    def _returning(self, place: PlaceKey, placement: Placement) -> Placement:
        if place in self._anew and place in self._rects:
            return self._opening_apart(place, placement)
        if (rect := self._rects.get(place)) is not None:
            return Placement(Mode.RETURNING, self._shown(place, rect))
        if placement.mode is Mode.FLOATING:
            return Placement(Mode.RETURNING, placement.rect)
        return Placement(Mode.FREE_AGAIN, placement.rect)

    def _opening_apart(self, place: PlaceKey, placement: Placement) -> Placement:
        """Open a frame as new, by its saved place but where no other frame is.

        The place is kept at once, so another frame opening in this pass avoids it.
        """
        self._anew.discard(place)
        saved = self._inside(self._rects.pop(place))
        others = [self._inside(rect) for rect in self._rects.values()]
        taken = {(rect.x, rect.y) for rect in others}
        steps = (self._STEP, -self._STEP)  # back from an edge it would be held at
        spots = [self._stepped(saved, step, taken) for step in steps]
        held = [self._inside(spot) for spot in spots]
        apart = [spot for spot in held if (spot.x, spot.y) not in taken]
        spot = next(iter(apart), spots[0])
        x, y = spot.x, spot.y
        self._rects[place] = spot
        if placement.mode is Mode.FLOATING:
            seed = placement.rect
            seeded = self._inside(Rect(x, y, seed.width, seed.height))
            return Placement(Mode.RETURNING, seeded)
        return Placement(Mode.FREE_AGAIN, Rect(x, y, 0.0, 0.0))

    @staticmethod
    def _stepped(rect: Rect, step: float, taken: set[tuple[float, float]]) -> Rect:
        """Return ``rect`` moved along the diagonal to the first corner not taken."""
        x, y = rect.x, rect.y
        while (x, y) in taken:
            x, y = x + step, y + step
        return Rect(x, y, rect.width, rect.height)

    def _refitted(self, place: PlaceKey, placement: Placement) -> Placement:
        """Move a held frame when the area has changed, else leave it be."""
        before, rect = self._held[place], self._rects[place]
        if self._inside(rect) == before:
            return placement
        return Placement(Mode.RETURNING, self._shown(place, rect))

    def _shown(self, place: PlaceKey, rect: Rect) -> Rect:
        """Return where to show ``rect``, noting when that is not ``rect`` itself."""
        shown = self._inside(rect)
        if shown == rect:
            self._held.pop(place, None)
        else:
            self._held[place] = shown
        return shown

    def _inside(self, rect: Rect) -> Rect:
        area = self._region
        if not (area.width and area.height):
            return rect
        width = min(rect.width, area.width)
        height = min(rect.height, area.height)
        x = min(max(rect.x, area.x), area.x + area.width - width)
        y = min(max(rect.y, area.y), area.y + area.height - height)
        return Rect(x, y, width, height)

    def keep_only(self, frames: Iterable[HubScopedKey]) -> None:
        """Mark every frame not in ``frames`` displaced; its rect stays."""
        self._displaced |= self._rects.keys() - {PlaceKey.of(f) for f in frames}
