"""Streaming leaf-kind wiring: kinds a client grows by appending."""

from __future__ import annotations

from punt_lux.wire.model.elements.abc_kind_codec import KindCodec
from punt_lux.wire.model.elements.abc_kind_spec import AbcKindSpec
from punt_lux.wire.model.elements.abc_leaf_spec import LeafKindSpec
from punt_lux.wire.model.elements.log import LogElement
from punt_lux.wire.model.elements.log_codec import JsonLogDecoder, JsonLogEncoder

__all__ = ["StreamingLeafKinds"]


class StreamingLeafKinds:
    """Specs for leaf elements that carry a growing run of content."""

    @staticmethod
    def specs() -> list[AbcKindSpec]:
        """Return the streaming leaf specs."""
        return [
            LeafKindSpec(
                kind="log",
                codec=KindCodec(LogElement, JsonLogDecoder, JsonLogEncoder().encode),
            ),
        ]
