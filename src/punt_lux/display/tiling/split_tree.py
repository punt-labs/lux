"""SplitTree -- the dwindle binary tree of tiled frames and where each tile sits."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from punt_lux.display.tiling.gaps import Gaps
from punt_lux.display.tiling.place_key import PlaceKey
from punt_lux.display.tiling.split_nodes import (
    EmptyNode,
    Leaf,
    Node,
    Orientation,
    Split,
    Vacant,
)

if TYPE_CHECKING:
    from punt_lux.display.tiling.direction import Direction
    from punt_lux.wire.model.geometry import Rect
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["SplitTree"]

# Float slack for edges that meet exactly in theory.
_EPSILON = 1e-6


class SplitTree:
    """Own the tiled frames and answer "where is each tile" for a region.

    Knows no focus, no full screen, no floating frames and no key. Every split
    keeps the orientation it was made with; only ``toggle_split`` flips one.
    """

    _root: Node
    __slots__ = ("_root",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._root = EmptyNode()
        return self

    def __len__(self) -> int:
        return len(self._root.frames())

    def __contains__(self, frame: object) -> bool:
        return frame in self._root.frames()

    @property
    def frames(self) -> tuple[HubScopedKey, ...]:
        """Return the tiled frames in tree order, first to second."""
        return self._root.frames()

    def rects(
        self, region: Rect, gaps: Gaps | None = None
    ) -> dict[HubScopedKey, Rect]:  # PY-TS-14 OK: None means the minimal spacing
        """Return each tile's rect inside ``region``.

        The tiled area is ``region`` inset by the outer gaps; neighbours sit
        ``side`` apart left and right and ``stacked`` apart one above the other.
        A tile's border lies inside its rect.
        """
        gaps = (Gaps.minimal() if gaps is None else gaps).scaled()
        out: dict[HubScopedKey, Rect] = {}
        self._root.place(gaps.inset(region), gaps, out)
        return out

    def insert(
        self,
        focused: HubScopedKey,
        new: HubScopedKey,
        region: Rect,
        gaps: Gaps | None = None,  # PY-TS-14 OK: None means the minimal spacing
    ) -> None:
        """Add ``new`` by splitting the tile ``focused``, which keeps the first half.

        The split is side by side when the focused tile's rect is wider than
        tall, else stacked, at a fixed ratio of one half. The first tile of an
        empty tree becomes the root and ``focused`` is ignored.

        Raises:
            ValueError: ``new`` is already tiled, or ``focused`` is not.
        """
        if new in self:
            msg = f"frame already tiled: {new}"
            raise ValueError(msg)
        if not self:
            if isinstance(self._root, EmptyNode):
                self._root = Leaf(new)
                return
            # Only absent tiles: the new one has the region until they return.
            orientation = Orientation.for_rect(region)
            self._root = Split(orientation, self._root, Leaf(new))
            return
        if focused not in self:
            msg = f"cannot split a frame that is not tiled: {focused}"
            raise ValueError(msg)
        orientation = Orientation.for_rect(self.rects(region, gaps)[focused])
        self._root = self._root.replaced(
            focused, Split(orientation, Leaf(focused), Leaf(new))
        )

    def remove(self, frame: HubScopedKey) -> None:
        """Take ``frame`` out; its sibling takes the space. Unknown is a no-op."""
        self._root = self._root.without(frame)

    def vacate(self, frame: HubScopedKey) -> None:
        """Keep ``frame``'s tile while it is away; it takes no space meanwhile."""
        self._root = self._root.replaced(frame, Vacant(PlaceKey.of(frame)))

    def occupy(self, place: PlaceKey, frame: HubScopedKey) -> None:
        """Put ``frame`` back in the tile kept under ``place``."""
        self._root = self._root.occupied(place, frame)

    def give_up(self, place: PlaceKey) -> None:
        """Forget the absent tile ``place``. Unknown is a no-op."""
        self._root = self._root.without_place(place)

    def to_wire(self) -> dict[str, object] | None:
        """Return every tile, here or away, as the layout file holds them."""
        return self._root.to_wire()

    def read(self, raw: object) -> None:
        """Take the saved tiles, all of them away.

        Raises:
            ValueError: ``raw`` is not a saved tree.
        """
        self._root = Node.from_wire(raw)

    def swap(self, a: HubScopedKey, b: HubScopedKey) -> None:
        """Exchange the places of two tiled frames.

        Raises:
            ValueError: either frame is not tiled.
        """
        for frame in (a, b):
            if frame not in self:
                msg = f"cannot swap a frame that is not tiled: {frame}"
                raise ValueError(msg)
        self._root = self._root.renamed(lambda k: b if k == a else a if k == b else k)

    def toggle_split(self, frame: HubScopedKey) -> None:
        """Flip the orientation of the split directly above ``frame``.

        A lone tile has no split; the call changes nothing.
        """
        self._root = self._root.toggled_parent_of(frame)

    def neighbours(
        self,
        frame: HubScopedKey,
        direction: Direction,
        region: Rect,
        gaps: Gaps | None = None,  # PY-TS-14 OK: None means the minimal spacing
    ) -> tuple[HubScopedKey, ...]:
        """Return the nearest tiles from ``frame`` toward ``direction``.

        Candidates lie wholly past the tile's edge that way and overlap it on the
        other axis. Several can tie for nearest; all are returned, in tree
        order, for the caller to break by recency. Empty at an edge.
        """
        rects = self.rects(region, gaps)
        here = rects[frame]
        distances = {
            key: distance
            for key, rect in rects.items()
            if key != frame
            and direction.overlaps_across(here, rect)
            and (distance := direction.gap_from(here, rect)) >= -_EPSILON
        }
        if not distances:
            return ()
        nearest = min(distances.values())
        return tuple(
            k
            for k in self._root.frames()
            if k in distances and abs(distances[k] - nearest) <= _EPSILON
        )
