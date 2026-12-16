"""The ``tree`` kind's decode/encode spec: content leaf with one interaction."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.wire.model.elements.abc_kind_codec import KindCodec
from punt_lux.wire.model.elements.abc_leaf_spec import LeafKindSpec
from punt_lux.wire.model.elements.tree import TreeElement
from punt_lux.wire.model.elements.tree_codec import JsonTreeDecoder, JsonTreeEncoder
from punt_lux.wire.model.standalone_node_selection_handler import (
    build_standalone_node_selection_handler_decoder,
)

if TYPE_CHECKING:
    from punt_lux.wire.model.elements.abc_kind_spec import AbcKindSpec

__all__ = ["TreeKind"]


@final
class TreeKind:
    """Builds the tree's spec: its codec plus the node-click handler decoder."""

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    @staticmethod
    def spec() -> AbcKindSpec:
        """Return the tree's leaf spec."""
        return LeafKindSpec(
            kind="tree",
            codec=KindCodec(TreeElement, JsonTreeDecoder, JsonTreeEncoder().encode),
            handler_builder=build_standalone_node_selection_handler_decoder,
        )
