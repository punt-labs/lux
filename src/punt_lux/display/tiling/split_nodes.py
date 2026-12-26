"""The nodes of the dwindle tree: nothing, a tile, an absent tile, or a split."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, final, override

from punt_lux.display.tiling.json_shape import JsonShape
from punt_lux.display.tiling.place_key import PlaceKey
from punt_lux.wire.model.geometry import Rect

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.tiling.gaps import Gaps
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["EmptyNode", "Leaf", "Node", "Orientation", "Split", "Vacant"]


class Orientation(Enum):
    """How a split divides its rect: ``SIDE_BY_SIDE`` is left|right, else top/bottom."""

    SIDE_BY_SIDE = "side_by_side"
    STACKED = "stacked"

    @classmethod
    def for_rect(cls, rect: Rect) -> Orientation:
        """Return side by side for a rect wider than tall, else stacked."""
        return cls.SIDE_BY_SIDE if rect.width > rect.height else cls.STACKED

    def flipped(self) -> Orientation:
        """Return the other orientation."""
        if self is Orientation.SIDE_BY_SIDE:
            return Orientation.STACKED
        return Orientation.SIDE_BY_SIDE

    def halves(self, rect: Rect, gaps: Gaps) -> tuple[Rect, Rect]:
        """Return the first and second half of ``rect``, parted as ``gaps`` say."""
        if self is Orientation.SIDE_BY_SIDE:
            gap = gaps.side
            w = max((rect.width - gap) / 2.0, 0.0)
            return (
                Rect(rect.x, rect.y, w, rect.height),
                Rect(rect.x + w + gap, rect.y, w, rect.height),
            )
        gap = gaps.stacked
        h = max((rect.height - gap) / 2.0, 0.0)
        return (
            Rect(rect.x, rect.y, rect.width, h),
            Rect(rect.x, rect.y + h + gap, rect.width, h),
        )


class Node(ABC):
    """A subtree of the dwindle tree; every operation returns a new subtree."""

    __slots__ = ()

    @classmethod
    def from_wire(cls, raw: object) -> Node:
        """Read a saved subtree; every tile in it is absent.

        Raises:
            ValueError: ``raw`` is not a subtree :meth:`to_wire` wrote.
        """
        if raw is None:
            return EmptyNode()
        match JsonShape.mapping(raw):
            case {"split": str(orientation), "first": first, "second": second}:
                return Split(
                    Orientation(orientation),
                    Node.from_wire(first),
                    Node.from_wire(second),
                )
            case {"frame": place}:
                return Vacant(PlaceKey.from_wire(place))
            case _:
                msg = f"not a tile tree: {raw!r}"
                raise ValueError(msg)

    @abstractmethod
    def to_wire(self) -> dict[str, object] | None:
        """Return what the layout file holds; ``None`` is an empty tree."""

    @abstractmethod
    def frames(self) -> tuple[HubScopedKey, ...]:
        """Return the tiles that are here, first to second."""

    @abstractmethod
    def place(self, region: Rect, gaps: Gaps, out: dict[HubScopedKey, Rect]) -> None:
        """Write the rect of each tile that is here into ``out``, ``gaps`` apart."""

    @abstractmethod
    def replaced(self, key: HubScopedKey, node: Node) -> Node:
        """Return this subtree with the tile ``key`` replaced by ``node``."""

    @abstractmethod
    def without(self, key: HubScopedKey) -> Node:
        """Return this subtree without ``key``; a sibling takes its parent's place."""

    @abstractmethod
    def occupied(self, place: PlaceKey, key: HubScopedKey) -> Node:
        """Return this subtree with ``key`` back in the absent tile ``place``."""

    @abstractmethod
    def without_place(self, place: PlaceKey) -> Node:
        """Return this subtree with the absent tile ``place`` given up."""

    @abstractmethod
    def renamed(self, rename: Callable[[HubScopedKey], HubScopedKey]) -> Node:
        """Return this subtree with every tile's key mapped through ``rename``."""

    @abstractmethod
    def toggled_parent_of(self, key: HubScopedKey) -> Node:
        """Return this subtree with the nearest visible split over ``key`` flipped."""


@final
@dataclass(frozen=True, slots=True)
class EmptyNode(Node):
    """A tree with no tiles."""

    @override
    def to_wire(self) -> dict[str, object] | None:
        """Return ``None``: there is nothing to keep."""
        return None

    @override
    def frames(self) -> tuple[HubScopedKey, ...]:
        """Return no tiles."""
        return ()

    @override
    def place(self, region: Rect, gaps: Gaps, out: dict[HubScopedKey, Rect]) -> None:
        """Write nothing."""

    @override
    def replaced(self, key: HubScopedKey, node: Node) -> Node:
        """Return this tree."""
        return self

    @override
    def without(self, key: HubScopedKey) -> Node:
        """Return this tree."""
        return self

    @override
    def occupied(self, place: PlaceKey, key: HubScopedKey) -> Node:
        """Return this tree."""
        return self

    @override
    def without_place(self, place: PlaceKey) -> Node:
        """Return this tree."""
        return self

    @override
    def renamed(self, rename: Callable[[HubScopedKey], HubScopedKey]) -> Node:
        """Return this tree."""
        return self

    @override
    def toggled_parent_of(self, key: HubScopedKey) -> Node:
        """Return this tree."""
        return self


@final
@dataclass(frozen=True, slots=True)
class Leaf(Node):
    """One tiled frame that is here."""

    key: HubScopedKey

    @override
    def to_wire(self) -> dict[str, object]:
        """Return the tile under the name its place is kept by."""
        return {"frame": PlaceKey.of(self.key).to_wire()}

    @override
    def frames(self) -> tuple[HubScopedKey, ...]:
        """Return this tile."""
        return (self.key,)

    @override
    def place(self, region: Rect, gaps: Gaps, out: dict[HubScopedKey, Rect]) -> None:
        """Write this tile's rect into ``out``."""
        out[self.key] = region

    @override
    def replaced(self, key: HubScopedKey, node: Node) -> Node:
        """Return ``node`` if this is the tile ``key``, else this leaf."""
        return node if self.key == key else self

    @override
    def without(self, key: HubScopedKey) -> Node:
        """Return an empty tree if this is the tile ``key``, else this leaf."""
        return EmptyNode() if self.key == key else self

    @override
    def occupied(self, place: PlaceKey, key: HubScopedKey) -> Node:
        """Return this leaf; it is not absent."""
        return self

    @override
    def without_place(self, place: PlaceKey) -> Node:
        """Return this leaf; it is not absent."""
        return self

    @override
    def renamed(self, rename: Callable[[HubScopedKey], HubScopedKey]) -> Node:
        """Return a leaf holding the renamed key."""
        return Leaf(rename(self.key))

    @override
    def toggled_parent_of(self, key: HubScopedKey) -> Node:
        """Return this leaf; a leaf has no split to flip."""
        return self


@final
@dataclass(frozen=True, slots=True)
class Vacant(Node):
    """The tile of a frame that is not here: it takes no space."""

    absent: PlaceKey

    @override
    def to_wire(self) -> dict[str, object]:
        """Return the tile as a present one is written."""
        return {"frame": self.absent.to_wire()}

    @override
    def frames(self) -> tuple[HubScopedKey, ...]:
        """Return no tiles: this one is away."""
        return ()

    @override
    def place(self, region: Rect, gaps: Gaps, out: dict[HubScopedKey, Rect]) -> None:
        """Write nothing."""

    @override
    def replaced(self, key: HubScopedKey, node: Node) -> Node:
        """Return this tile."""
        return self

    @override
    def without(self, key: HubScopedKey) -> Node:
        """Return this tile."""
        return self

    @override
    def occupied(self, place: PlaceKey, key: HubScopedKey) -> Node:
        """Return ``key``'s tile if this is its place, else this one."""
        return Leaf(key) if self.absent == place else self

    @override
    def without_place(self, place: PlaceKey) -> Node:
        """Return an empty tree if this is ``place``, else this tile."""
        return EmptyNode() if self.absent == place else self

    @override
    def renamed(self, rename: Callable[[HubScopedKey], HubScopedKey]) -> Node:
        """Return this tile."""
        return self

    @override
    def toggled_parent_of(self, key: HubScopedKey) -> Node:
        """Return this tile."""
        return self


@final
@dataclass(frozen=True, slots=True)
class Split(Node):
    """Two subtrees side by side or stacked; the orientation is fixed at creation.

    While one side has no tile here, the other has the whole rect.
    """

    orientation: Orientation
    first: Node
    second: Node

    @override
    def to_wire(self) -> dict[str, object]:
        """Return the orientation and both sides."""
        return {
            "split": self.orientation.value,
            "first": self.first.to_wire(),
            "second": self.second.to_wire(),
        }

    @override
    def frames(self) -> tuple[HubScopedKey, ...]:
        """Return the tiles that are here, first to second."""
        return self.first.frames() + self.second.frames()

    @override
    def place(self, region: Rect, gaps: Gaps, out: dict[HubScopedKey, Rect]) -> None:
        """Divide ``region`` between the sides that have a tile here."""
        if not self.first.frames():
            self.second.place(region, gaps, out)
        elif not self.second.frames():
            self.first.place(region, gaps, out)
        else:
            first, second = self.orientation.halves(region, gaps)
            self.first.place(first, gaps, out)
            self.second.place(second, gaps, out)

    @override
    def replaced(self, key: HubScopedKey, node: Node) -> Node:
        """Return this split with the tile ``key`` replaced by ``node``."""
        return self._rebuilt(
            self.first.replaced(key, node), self.second.replaced(key, node)
        )

    @override
    def without(self, key: HubScopedKey) -> Node:
        """Return this split without ``key``; the sibling takes the parent's place."""
        return self._collapsed(self.first.without(key), self.second.without(key))

    @override
    def occupied(self, place: PlaceKey, key: HubScopedKey) -> Node:
        """Return this split with ``key`` back in ``place``."""
        return self._rebuilt(
            self.first.occupied(place, key), self.second.occupied(place, key)
        )

    @override
    def without_place(self, place: PlaceKey) -> Node:
        """Return this split with ``place`` given up."""
        return self._collapsed(
            self.first.without_place(place), self.second.without_place(place)
        )

    @override
    def renamed(self, rename: Callable[[HubScopedKey], HubScopedKey]) -> Node:
        """Return this split with every tile's key mapped through ``rename``."""
        return self._rebuilt(self.first.renamed(rename), self.second.renamed(rename))

    @override
    def toggled_parent_of(self, key: HubScopedKey) -> Node:
        """Flip the deepest split over ``key`` whose both sides have a tile here."""
        if key not in self.frames():
            return self
        deeper = self._rebuilt(
            self.first.toggled_parent_of(key), self.second.toggled_parent_of(key)
        )
        if deeper != self or not (self.first.frames() and self.second.frames()):
            return deeper
        return Split(self.orientation.flipped(), self.first, self.second)

    def _rebuilt(self, first: Node, second: Node) -> Split:
        return Split(self.orientation, first, second)

    def _collapsed(self, first: Node, second: Node) -> Node:
        if isinstance(first, EmptyNode):
            return second
        if isinstance(second, EmptyNode):
            return first
        return self._rebuilt(first, second)
