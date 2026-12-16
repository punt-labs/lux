"""TreeNode — a recursive ``label`` + ``id`` + ``children`` value in a ``tree``.

A node also carries ``open`` (it starts expanded) and ``color`` (a ``#RRGGBB``
text colour; ``""`` keeps the theme's), so a tree can show a failed branch open
and red.

A value family. Malformed nodes raise ``ValueError`` at the wire boundary
(PY-EH-1), before any ``TreeElement`` is constructed. ``to_dict`` is a
``@staticmethod`` (not an instance method) alongside the decode classmethods,
so ``ids()`` stays the sole *instance* method — a public-field dataclass with
two-plus instance methods reads as maximally disjoint to LCOM tooling even
when, as here, they share the same public fields (PY-OO-5's cohesion intent
holds; only the tool's ``self._*``-prefix heuristic misses public fields).
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, replace
from itertools import chain
from typing import Literal, final

from punt_lux.wire.model.elements.wire_require import WireRequire

__all__ = ["TreeNode"]

type ChildrenState = Literal["loaded", "unloaded"]
_CHILDREN_STATES: tuple[ChildrenState, ...] = ("loaded", "unloaded")
# ``loaded`` is the default, so it is the empty string the wire omits.
_STATE_ON_WIRE: dict[ChildrenState, str] = {"loaded": "", "unloaded": "unloaded"}


@final
@dataclass(frozen=True, slots=True)
class TreeNode:
    """One node in a tree: a ``label``, a stable ``id``, and recursive ``children``.

    ``open`` is the branch's expansion and the Hub owns it (DES-046): the Display
    applies the Hub's value on every push, a user toggle reaches the Hub as
    ``NodeToggled``, and an agent opens or closes a branch by patching ``nodes``.
    ``color`` is a ``#RRGGBB`` or ``#RRGGBBAA`` label colour, ``""`` for the theme's.

    ``children_state`` says whether the agent has sent this node's children.
    ``unloaded`` is a folder whose contents the agent has not listed: it draws as a
    branch, has no ``children`` and needs an ``id`` so an open can name it. The agent
    answers the open by patching ``nodes`` with the folder ``loaded``.
    """

    label: str
    children: tuple[TreeNode, ...] = ()
    id: str = ""
    open: bool = False
    color: str = ""
    children_state: ChildrenState = "loaded"

    def __post_init__(self) -> None:
        """Reject an ``unloaded`` node that has children or no id to be named by."""
        if self.children_state != "unloaded":
            return
        if self.children:
            msg = f"node {self.label!r} is unloaded but carries children"
            raise ValueError(msg)
        if not self.id:
            msg = f"node {self.label!r} is unloaded and needs an id to be opened by"
            raise ValueError(msg)

    def has_arrow(self) -> bool:
        """Report whether this node opens: it has children or is an unloaded folder."""
        return bool(self.children) or self.children_state == "unloaded"

    def is_toggleable_branch(self) -> bool:
        """Report whether this node has an id and opens, so a toggle can name it."""
        return bool(self.id) and self.has_arrow()

    def branch_ids(self) -> Iterator[str]:
        """Yield the id of this node and each descendant a toggle can name."""
        return (node.id for _, node in self.walk("") if node.is_toggleable_branch())

    def ids(self) -> Iterator[str]:
        """Return this node's own id (if set) and each descendant's, depth-first."""
        return chain(filter(None, (self.id,)), *(c.ids() for c in self.children))

    def walk(self, path: str) -> Iterator[tuple[str, TreeNode]]:
        """Return ``(path, node)`` for this node and each descendant, depth-first.

        ``path`` names this node (``nodes[0]``); a child's is ``<path>.children[i]``,
        the form a decode error uses, so a validator reports a node where a decoder
        would.
        """
        yield path, self
        for i, child in enumerate(self.children):
            yield from child.walk(f"{path}.children[{i}]")

    def with_open(self, node_id: str, *, is_open: bool) -> TreeNode:
        """Return this subtree with the node ``node_id`` set to ``is_open``."""
        return replace(
            self,
            open=is_open if self.id == node_id else self.open,
            children=tuple(
                c.with_open(node_id, is_open=is_open) for c in self.children
            ),
        )

    @staticmethod
    def resolved_dict(node: TreeNode) -> dict[str, object]:
        """Return ``node`` with every field explicit, for introspection."""
        return {
            "label": node.label,
            "id": node.id,
            "open": node.open,
            "color": node.color,
            "children_state": node.children_state,
            "children": [TreeNode.resolved_dict(c) for c in node.children],
        }

    @staticmethod
    def to_dict(node: TreeNode) -> dict[str, object]:
        """Return ``node``'s JSON-compatible wire mapping, recursing into children."""
        optional = (
            ("id", node.id),
            ("children", [TreeNode.to_dict(c) for c in node.children]),
            ("open", node.open),
            ("color", node.color),
            ("children_state", _STATE_ON_WIRE[node.children_state]),
        )
        return {"label": node.label, **{k: v for k, v in optional if v}}

    @classmethod
    def decode_all(cls, raw: object, where: str) -> tuple[TreeNode, ...]:
        """Decode a wire node list, raising with ``where`` naming a bad position."""
        seq = WireRequire.list_(raw, where)
        return tuple(cls._decode_one(n, f"{where}[{i}]") for i, n in enumerate(seq))

    @classmethod
    def _decode_one(cls, raw: object, where: str) -> TreeNode:
        node = WireRequire.mapping(raw, where)
        return cls(
            label=WireRequire.string(
                node.get("label"), f"{where} is missing a string 'label'"
            ),
            id=WireRequire.string(node.get("id", ""), f"{where}.id must be a string"),
            children=cls.decode_all(node.get("children", []), f"{where}.children"),
            open=WireRequire.boolean(
                node.get("open", False), f"{where}.open must be a bool"
            ),
            color=WireRequire.color(node.get("color", ""), f"{where}.color"),
            children_state=cls._decode_state(
                node.get("children_state", "loaded"), where
            ),
        )

    @staticmethod
    def _decode_state(raw: object, where: str) -> ChildrenState:
        for state in _CHILDREN_STATES:
            if raw == state:
                return state
        msg = f"{where}.children_state must be one of {_CHILDREN_STATES}; got {raw!r}"
        raise ValueError(msg)
