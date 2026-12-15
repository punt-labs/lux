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
from dataclasses import dataclass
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

    ``open`` is the node's initial expansion: the Display applies it once, when
    the node first appears, so the user's own toggling is not undone by a re-push.

    ``children_state`` says whether the agent has sent this node's children.
    ``unloaded`` is a folder whose contents the agent has not listed: it draws as
    a branch, has no ``children``, and needs an ``id`` so an open can name it. The
    agent answers an open by patching ``nodes`` with the folder ``loaded``.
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

    def ids(self) -> Iterator[str]:
        """Return this node's own id (if set) and each descendant's, depth-first."""
        return chain(filter(None, (self.id,)), *(c.ids() for c in self.children))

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
            color=WireRequire.string(
                node.get("color", ""), f"{where}.color must be a string"
            ),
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
