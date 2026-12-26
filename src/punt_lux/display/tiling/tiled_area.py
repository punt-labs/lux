"""TiledArea -- the tiles over a region, and whether one frame fills it."""

from __future__ import annotations

from types import MappingProxyType
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.tiling.gaps import Gaps
from punt_lux.display.tiling.placement import Mode, Placement
from punt_lux.display.tiling.split_tree import SplitTree
from punt_lux.wire.model.geometry import Rect

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from punt_lux.display.tiling.direction import Direction
    from punt_lux.display.tiling.place_key import PlaceKey
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["TiledArea"]


@final
class TiledArea:
    """Own the split tree, the gaps, the region and the rects they give.

    Every change to the tiles or the region brings the rects up to date.
    It also owns the full-screen flag: the frame that fills the region is the
    selected one, which the caller knows.
    """

    _gaps: Gaps
    _tree: SplitTree
    _region: Rect
    _rects: dict[HubScopedKey, Rect]
    _is_full: bool
    __slots__ = ("_gaps", "_is_full", "_rects", "_region", "_tree")

    def __new__(
        cls,
        gaps: Gaps | None = None,  # PY-TS-14 OK: None is the minimal spacing
    ) -> Self:
        self = super().__new__(cls)
        self._gaps = Gaps.minimal() if gaps is None else gaps
        self._tree = SplitTree()
        self._region = Rect(0.0, 0.0, 0.0, 0.0)
        self._rects = {}
        self._is_full = False
        return self

    def __contains__(self, frame: object) -> bool:
        return frame in self._tree

    @property
    def region(self) -> Rect:
        """Return the region the tiles are laid out over."""
        return self._region

    @property
    def rects(self) -> Mapping[HubScopedKey, Rect]:
        """Return each tile's rect."""
        return MappingProxyType(self._rects)

    @property
    def is_full(self) -> bool:
        """Return whether the selected frame fills the region."""
        return self._is_full

    def toggle_full(self) -> None:
        """Make the selected frame fill the region, or give the region back."""
        self._is_full = not self._is_full

    def end_full(self) -> None:
        """Give the region back to the tiles."""
        self._is_full = False

    def fit(self, region: Rect) -> None:
        """Lay the tiles out over ``region``."""
        self._region = region
        self._refit()

    def insert(self, new: HubScopedKey, recent: Sequence[HubScopedKey]) -> None:
        """Tile ``new`` by splitting the first tiled frame in ``recent``.

        With nothing else tiled, ``new`` takes the whole area.

        Raises:
            ValueError: ``new`` is already tiled, or other frames are tiled and
                none of them is in ``recent``.
        """
        target = next((f for f in recent if f != new and f in self._tree), new)
        self._tree.insert(target, new, self._region, self._gaps)
        self._refit()

    def remove(self, frame: HubScopedKey) -> None:
        """Take ``frame`` out; its sibling takes the space. Unknown is a no-op."""
        self._tree.remove(frame)
        self._refit()

    def take_tile(self, frame: HubScopedKey, recency: Sequence[HubScopedKey]) -> None:
        """Tile ``frame``; a tile coming in ends full screen."""
        self._is_full = False
        self.insert(frame, recency)

    def release_selected(self, frame: HubScopedKey) -> None:
        """Let the selected ``frame`` go; its leaving ends full screen."""
        self._is_full = False
        self.remove(frame)

    def vacate(self, frame: HubScopedKey) -> None:
        """Keep ``frame``'s tile while it is away; the others take its space."""
        self._tree.vacate(frame)
        self._refit()

    def occupy(self, place: PlaceKey, frame: HubScopedKey) -> None:
        """Put ``frame`` back in the tile kept under ``place``."""
        self._tree.occupy(place, frame)
        self._refit()

    def give_up(self, place: PlaceKey) -> None:
        """Forget the absent tile ``place``."""
        self._tree.give_up(place)

    def to_wire(self) -> dict[str, object] | None:
        """Return every tile as the layout file holds them."""
        return self._tree.to_wire()

    def read(self, raw: object) -> None:
        """Take the saved tiles, all of them away.

        Raises:
            ValueError: ``raw`` is not a saved tree.
        """
        self._tree.read(raw)
        self._refit()

    def swap(self, a: HubScopedKey, b: HubScopedKey) -> None:
        """Exchange the places of two tiles.

        Raises:
            ValueError: either frame is not tiled.
        """
        self._tree.swap(a, b)
        self._refit()

    def toggle_split(self, frame: HubScopedKey) -> None:
        """Flip the orientation of the split directly above ``frame``."""
        self._tree.toggle_split(frame)
        self._refit()

    def neighbours(
        self, frame: HubScopedKey, direction: Direction
    ) -> tuple[HubScopedKey, ...]:
        """Return the nearest tiles from ``frame`` toward ``direction``."""
        return self._tree.neighbours(frame, direction, self._region, self._gaps)

    def placement(
        self,
        frame: HubScopedKey,
        selected: HubScopedKey | None,  # PY-TS-14 OK: no frame is selected
    ) -> Placement:
        """Return where ``frame``, a tiled frame that does not float, goes.

        In full screen the selected frame fills the region and hides the rest,
        floating frames included.
        """
        if not self._is_full:
            return Placement(Mode.TILED, self._rects[frame])
        if frame == selected:
            return Placement(Mode.FULLSCREEN, self._region)
        return Placement.hidden()

    def _refit(self) -> None:
        self._rects = self._tree.rects(self._region, self._gaps)
