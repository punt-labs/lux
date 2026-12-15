"""``TreeNodes`` — a tree's root nodes, knowing their own ids and open flags."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.wire.model.elements.tree_node import TreeNode

if TYPE_CHECKING:
    from collections.abc import Iterator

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
