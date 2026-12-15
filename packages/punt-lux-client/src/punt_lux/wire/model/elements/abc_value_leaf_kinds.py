"""Leaf-kind specs for the value-input family (kinds that fire ``ValueChanged``)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from punt_lux.wire.model.standalone_color_picker_handler import (
    build_standalone_color_picker_handler_decoder,
)
from punt_lux.wire.model.standalone_input_number_handler import (
    build_standalone_input_number_handler_decoder,
)
from punt_lux.wire.model.standalone_input_text_handler import (
    build_standalone_input_text_handler_decoder,
)
from punt_lux.wire.model.standalone_slider_handler import (
    build_standalone_slider_handler_decoder,
)

from .abc_kind_codec import KindCodec
from .abc_leaf_spec import LeafKindSpec
from .checkbox import CheckboxElement
from .checkbox_codec import JsonCheckboxDecoder, JsonCheckboxEncoder
from .color_picker import ColorPickerElement
from .color_picker_codec import JsonColorPickerDecoder, JsonColorPickerEncoder
from .combo import ComboElement
from .combo_codec import JsonComboDecoder, JsonComboEncoder
from .input_number import InputNumberElement
from .input_number_codec import JsonInputNumberDecoder, JsonInputNumberEncoder
from .input_text import InputTextElement
from .input_text_codec import JsonInputTextDecoder, JsonInputTextEncoder
from .radio import RadioElement
from .radio_codec import JsonRadioDecoder, JsonRadioEncoder
from .slider import SliderElement
from .slider_codec import JsonSliderDecoder, JsonSliderEncoder
from .value_change_handlers import build_standalone_value_handler_decoder

if TYPE_CHECKING:
    from .abc_kind_spec import AbcKindSpec

__all__ = ["ValueLeafKinds"]


class ValueLeafKinds:
    """Assembles the leaf specs of the value-input kinds."""

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    @staticmethod
    def specs() -> list[AbcKindSpec]:
        """Return the specs for the value-input leaves."""
        return [
            LeafKindSpec(
                kind="checkbox",
                codec=KindCodec(
                    CheckboxElement, JsonCheckboxDecoder, JsonCheckboxEncoder().encode
                ),
                handler_builder=build_standalone_value_handler_decoder,
            ),
            LeafKindSpec(
                kind="input_text",
                codec=KindCodec(
                    InputTextElement,
                    JsonInputTextDecoder,
                    JsonInputTextEncoder().encode,
                ),
                handler_builder=build_standalone_input_text_handler_decoder,
            ),
            LeafKindSpec(
                kind="input_number",
                codec=KindCodec(
                    InputNumberElement,
                    JsonInputNumberDecoder,
                    JsonInputNumberEncoder().encode,
                ),
                handler_builder=build_standalone_input_number_handler_decoder,
            ),
            LeafKindSpec(
                kind="slider",
                codec=KindCodec(
                    SliderElement, JsonSliderDecoder, JsonSliderEncoder().encode
                ),
                handler_builder=build_standalone_slider_handler_decoder,
            ),
            LeafKindSpec(
                kind="color_picker",
                codec=KindCodec(
                    ColorPickerElement,
                    JsonColorPickerDecoder,
                    JsonColorPickerEncoder().encode,
                ),
                handler_builder=build_standalone_color_picker_handler_decoder,
            ),
            LeafKindSpec(
                kind="combo",
                codec=KindCodec(
                    ComboElement, JsonComboDecoder, JsonComboEncoder().encode
                ),
                handler_builder=build_standalone_value_handler_decoder,
            ),
            LeafKindSpec(
                kind="radio",
                codec=KindCodec(
                    RadioElement, JsonRadioDecoder, JsonRadioEncoder().encode
                ),
                handler_builder=build_standalone_value_handler_decoder,
            ),
        ]
