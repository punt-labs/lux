"""``TreeNodes`` — a tree's root nodes, knowing their own ids and open flags."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.wire.model.elements.tree_node import TreeNode
from punt_lux.wire.model.node_toggle_interaction import NodeToggled

if TYPE_CHECKING:
    from collections.abc import Iterator

    from punt_lux.wire.model.node_event import NodeEvent

__all__ = ["TreeNodes"]


@final
class TreeNodes:
    """The root ``TreeNode`` values of one tree, asked about by id."""

    _roots: tuple[TreeNode, ...]
    __slots__ = ("_roots",)

    def __new__(cls, roots: tuple[TreeNode, ...] = ()) -> Self:
        self = super().__new__(cls)
        self._roots = roots
        return self

    @property
    def roots(self) -> tuple[TreeNode, ...]:
        """Return the top-level nodes, each a recursive ``TreeNode`` value."""
        return self._roots

    def has(self, node_id: str) -> bool:
        """Report whether a node with ``node_id`` is in the tree."""
        return any(node_id in root.ids() for root in self._roots)

    def branch_ids(self) -> frozenset[str]:
        """Return the id of every node that has children."""
        return frozenset(id_ for root in self._roots for id_ in root.branch_ids())

    def is_branch(self, node_id: str) -> bool:
        """Report whether ``node_id`` names a node that has children."""
        return any(node_id in root.branch_ids() for root in self._roots)

    def accepts(self, event: NodeEvent) -> bool:
        """Report whether ``event`` still names what it acted on.

        Any event needs its node to exist. A toggle also needs it to be a branch:
        an event from a scene where the node had children must not act on a leaf.
        """
        if isinstance(event, NodeToggled):
            return self.is_branch(event.node_id)
        return self.has(event.node_id)

    def ids(self) -> frozenset[str]:
        """Return every non-empty node id, including hidden descendants."""
        return frozenset(id_ for root in self._roots for id_ in root.ids())

    def walk(self) -> Iterator[tuple[str, TreeNode]]:
        """Return ``(path, node)`` for every node, depth-first, in decode-error form."""
        for i, root in enumerate(self._roots):
            yield from root.walk(f"nodes[{i}]")

    def wire_with_open(self, node_id: str, *, is_open: bool) -> list[dict[str, object]]:
        """Return the roots as a wire list with ``node_id``'s open state set."""
        return [
            TreeNode.to_dict(root.with_open(node_id, is_open=is_open))
            for root in self._roots
        ]
