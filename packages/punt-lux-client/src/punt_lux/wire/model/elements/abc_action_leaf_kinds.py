"""Leaf-kind specs for the action and selection kinds."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from punt_lux.wire.model.standalone_button_handler import (
    build_standalone_button_handler_decoder,
)
from punt_lux.wire.model.standalone_markdown_handler import (
    build_standalone_markdown_handler_decoder,
)
from punt_lux.wire.model.standalone_row_selection_handler import (
    build_standalone_row_selection_handler_decoder,
)

from .abc_kind_codec import KindCodec
from .abc_kind_specs import DialogKindSpec
from .abc_leaf_spec import LeafKindSpec
from .button import ButtonElement
from .button_codec import JsonButtonDecoder, JsonButtonEncoder
from .button_sugar import ButtonWireSugar
from .dialog import DialogElement
from .dialog_codec import JsonDialogDecoder, JsonDialogEncoder
from .markdown import MarkdownElement
from .markdown_codec import JsonMarkdownDecoder, JsonMarkdownEncoder
from .selectable import SelectableElement
from .selectable_codec import JsonSelectableDecoder, JsonSelectableEncoder
from .table import TableElement
from .table_codec import JsonTableDecoder, JsonTableEncoder
from .value_change_handlers import build_standalone_value_handler_decoder

if TYPE_CHECKING:
    from .abc_kind_spec import AbcKindSpec

__all__ = ["ActionLeafKinds"]


class ActionLeafKinds:
    """Assembles the leaf specs of the action and selection kinds."""

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    @staticmethod
    def specs() -> list[AbcKindSpec]:
        """Return the specs for the action and selection leaves."""
        return [
            DialogKindSpec(
                codec=KindCodec(
                    DialogElement, JsonDialogDecoder, JsonDialogEncoder().encode
                ),
            ),
            LeafKindSpec(
                kind="button",
                codec=KindCodec(
                    ButtonElement, JsonButtonDecoder, JsonButtonEncoder().encode
                ),
                handler_builder=build_standalone_button_handler_decoder,
                pre_decode=ButtonWireSugar.canonicalize,
                wants_publish_sink=True,
            ),
            LeafKindSpec(
                kind="selectable",
                codec=KindCodec(
                    SelectableElement,
                    JsonSelectableDecoder,
                    JsonSelectableEncoder().encode,
                ),
                handler_builder=build_standalone_value_handler_decoder,
            ),
            LeafKindSpec(
                kind="markdown",
                codec=KindCodec(
                    MarkdownElement, JsonMarkdownDecoder, JsonMarkdownEncoder().encode
                ),
                handler_builder=build_standalone_markdown_handler_decoder,
            ),
            LeafKindSpec(
                kind="table",
                codec=KindCodec(
                    TableElement, JsonTableDecoder, JsonTableEncoder().encode
                ),
                handler_builder=build_standalone_row_selection_handler_decoder,
            ),
        ]
