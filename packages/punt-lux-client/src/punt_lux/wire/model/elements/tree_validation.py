"""``TreeValidator`` — the tree's self-validation (DES-039).

Mirrors ``TableValidator``: node well-formedness (a non-mapping node, a
missing ``label``) is already rejected at the wire boundary by
``TreeNode.decode_all``, so nothing is left for ``validate()`` to report about
node *shape*. What remains — and what this class reports — is selection
*content*, exactly the class of error ``TableValidator`` reports for a
selectable grid: a selected id naming no live node, a single-mode selection
holding more than one id, an anchor that is not itself selected, and a
duplicate non-empty id among the live nodes (which would make a selected id
ambiguous). A display-only (``none``-mode) tree has none of these
constraints — selection machinery does not exist for it.

Ids matter whenever something is addressed by them: a selectable tree, or one
with a declared ``node_selected`` / ``node_toggled`` handler. There every node
needs an id (a node without one cannot be clicked, selected or reported, and
fails silently otherwise) and no two nodes may share one. Each is reported by the
node's path, in the form a decode error uses.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.wire.model.elements.tree_handlers import TreeHandlers
from punt_lux.wire.model.elements.tree_nodes import TreeNodes
from punt_lux.wire.model.validation import ValidationError

if TYPE_CHECKING:
    from collections.abc import Iterator

    from punt_lux.wire.model.elements.tree import TreeElement

__all__ = ["TreeValidator"]


@final
class TreeValidator:
    """Collect a ``TreeElement``'s self-validation errors."""

    _elem: TreeElement
    __slots__ = ("_elem",)

    def __new__(cls, elem: TreeElement) -> Self:
        self = super().__new__(cls)
        self._elem = elem
        return self

    def errors(self) -> tuple[ValidationError, ...]:
        """Return the id errors when ids matter, then the selection errors."""
        ids = self._id_errors() if TreeHandlers.address_nodes_by_id(self._elem) else ()
        return (*ids, *self._selection_errors())

    def _id_errors(self) -> Iterator[ValidationError]:
        """Report each node without an id and each repeated id, by path."""
        seen: set[str] = set()
        for path, node in TreeNodes(self._elem.nodes).walk():
            if not node.id:
                yield self._error(f"{path} has no id, so it cannot be selected")
            elif node.id in seen:
                yield self._error(f"{path} has a duplicate node id {node.id!r}")
            seen.add(node.id)

    def _selection_errors(self) -> Iterator[ValidationError]:
        """Report a selection naming no node, breaking its mode or losing its anchor."""
        if self._elem.selection_mode == "none":
            return
        selected = self._elem.selected_node_ids
        live = TreeNodes(self._elem.nodes).ids()
        for node_id in sorted(selected - live):
            yield self._error(f"selected id {node_id!r} names no node")
        if self._elem.selection_mode == "single" and len(selected) > 1:
            yield self._error("single-select holds more than one node")
        anchor = self._elem.anchor_node_id
        if anchor and anchor not in selected:
            yield self._error(f"anchor {anchor!r} is not a selected node")

    def _error(self, message: str) -> ValidationError:
        """Build a tree ValidationError carrying the element's identity."""
        return ValidationError(
            element_id=self._elem.id, element_kind=self._elem.kind, message=message
        )
