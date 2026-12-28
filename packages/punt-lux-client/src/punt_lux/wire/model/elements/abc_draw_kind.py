"""The draw kind's decoder also accepts region selection handlers."""

from __future__ import annotations

from typing import TYPE_CHECKING, final

from punt_lux.wire.model.elements.abc_kind_codec import KindCodec
from punt_lux.wire.model.elements.abc_leaf_spec import LeafKindSpec
from punt_lux.wire.model.elements.draw import DrawElement
from punt_lux.wire.model.elements.draw_codec import JsonDrawDecoder, JsonDrawEncoder
from punt_lux.wire.model.elements.value_change_handlers import (
    build_standalone_value_handler_decoder,
)

if TYPE_CHECKING:
    from punt_lux.wire.model.elements.abc_kind_spec import AbcKindSpec


@final
class DrawKind:
    """Bind a canvas to its tier's event handling and publishing context."""

    @staticmethod
    def spec() -> AbcKindSpec:
        """Return the draw leaf spec."""
        return LeafKindSpec(
            kind="draw",
            codec=KindCodec(DrawElement, JsonDrawDecoder, JsonDrawEncoder().encode),
            handler_builder=build_standalone_value_handler_decoder,
        )
