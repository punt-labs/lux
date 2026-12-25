"""The nodes of the dwindle tree: an empty tree, a tile, or a split of two subtrees."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, final, override

from punt_lux.wire.model.geometry import Rect

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.tiling.gaps import Gaps
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["EmptyNode", "Leaf", "Node", "Orientation", "Split"]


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

    @abstractmethod
    def frames(self) -> tuple[HubScopedKey, ...]:
        """Return the tiles under this node, first to second."""

    @abstractmethod
    def place(self, region: Rect, gaps: Gaps, out: dict[HubScopedKey, Rect]) -> None:
        """Write each tile's rect into ``out``, ``gaps`` apart."""

    @abstractmethod
    def replaced(self, key: HubScopedKey, node: Node) -> Node:
        """Return this subtree with the tile ``key`` replaced by ``node``."""

    @abstractmethod
    def without(self, key: HubScopedKey) -> Node:
        """Return this subtree without ``key``; a sibling takes its parent's place."""

    @abstractmethod
    def renamed(self, rename: Callable[[HubScopedKey], HubScopedKey]) -> Node:
        """Return this subtree with every tile's key mapped through ``rename``."""

    @abstractmethod
    def toggled_parent_of(self, key: HubScopedKey) -> Node:
        """Return this subtree with the split directly above ``key`` flipped."""


@final
@dataclass(frozen=True, slots=True)
class EmptyNode(Node):
    """A tree with no tiles."""

    @override
    def frames(self) -> tuple[HubScopedKey, ...]:
        """Return the tiles under this node, first to second."""
        return ()

    @override
    def place(self, region: Rect, gaps: Gaps, out: dict[HubScopedKey, Rect]) -> None:
        """Write each tile's rect into ``out``; an empty tree has none."""

    @override
    def replaced(self, key: HubScopedKey, node: Node) -> Node:
        """Return this tree with the tile ``key`` replaced by ``node``."""
        return self

    @override
    def without(self, key: HubScopedKey) -> Node:
        """Return this tree without the tile ``key``."""
        return self

    @override
    def renamed(self, rename: Callable[[HubScopedKey], HubScopedKey]) -> Node:
        """Return this tree with every tile's key mapped through ``rename``."""
        return self

    @override
    def toggled_parent_of(self, key: HubScopedKey) -> Node:
        """Return this tree with the split directly above ``key`` flipped."""
        return self


@final
@dataclass(frozen=True, slots=True)
class Leaf(Node):
    """One tiled frame."""

    key: HubScopedKey

    @override
    def frames(self) -> tuple[HubScopedKey, ...]:
        """Return the tiles under this node, first to second."""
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
    def renamed(self, rename: Callable[[HubScopedKey], HubScopedKey]) -> Node:
        """Return a leaf holding the renamed key."""
        return Leaf(rename(self.key))

    @override
    def toggled_parent_of(self, key: HubScopedKey) -> Node:
        """Return this leaf; a leaf has no split to flip."""
        return self


@final
@dataclass(frozen=True, slots=True)
class Split(Node):
    """Two subtrees side by side or stacked; the orientation is fixed at creation."""

    orientation: Orientation
    first: Node
    second: Node

    @override
    def frames(self) -> tuple[HubScopedKey, ...]:
        """Return the tiles under this node, first to second."""
        return self.first.frames() + self.second.frames()

    @override
    def place(self, region: Rect, gaps: Gaps, out: dict[HubScopedKey, Rect]) -> None:
        """Divide ``region`` between the two subtrees and place each."""
        first, second = self.orientation.halves(region, gaps)
        self.first.place(first, gaps, out)
        self.second.place(second, gaps, out)

    @override
    def replaced(self, key: HubScopedKey, node: Node) -> Node:
        """Return this split with the tile ``key`` replaced by ``node``."""
        return Split(
            self.orientation,
            self.first.replaced(key, node),
            self.second.replaced(key, node),
        )

    @override
    def without(self, key: HubScopedKey) -> Node:
        """Return this split without ``key``; the sibling takes the parent's place."""
        first = self.first.without(key)
        second = self.second.without(key)
        if isinstance(first, EmptyNode):
            return second
        if isinstance(second, EmptyNode):
            return first
        return Split(self.orientation, first, second)

    @override
    def renamed(self, rename: Callable[[HubScopedKey], HubScopedKey]) -> Node:
        """Return this split with every tile's key mapped through ``rename``."""
        return Split(
            self.orientation, self.first.renamed(rename), self.second.renamed(rename)
        )

    @override
    def toggled_parent_of(self, key: HubScopedKey) -> Node:
        """Flip the split whose direct child is the tile ``key``; leave the rest."""
        if Leaf(key) in (self.first, self.second):
            return Split(self.orientation.flipped(), self.first, self.second)
        return Split(
            self.orientation,
            self.first.toggled_parent_of(key),
            self.second.toggled_parent_of(key),
        )
