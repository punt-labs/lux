"""Element — the union of every wire element kind, the one place it is declared."""

from __future__ import annotations

from punt_lux.wire.model.elements.button import ButtonElement
from punt_lux.wire.model.elements.checkbox import CheckboxElement
from punt_lux.wire.model.elements.collapsing_header import CollapsingHeaderElement
from punt_lux.wire.model.elements.color_picker import ColorPickerElement
from punt_lux.wire.model.elements.combo import ComboElement
from punt_lux.wire.model.elements.dialog import DialogElement
from punt_lux.wire.model.elements.draw import DrawElement
from punt_lux.wire.model.elements.group import GroupElement
from punt_lux.wire.model.elements.image import ImageElement
from punt_lux.wire.model.elements.input_number import InputNumberElement
from punt_lux.wire.model.elements.input_text import InputTextElement
from punt_lux.wire.model.elements.log import LogElement
from punt_lux.wire.model.elements.markdown import MarkdownElement
from punt_lux.wire.model.elements.modal import ModalElement
from punt_lux.wire.model.elements.plot import PlotElement
from punt_lux.wire.model.elements.progress import ProgressElement
from punt_lux.wire.model.elements.radio import RadioElement
from punt_lux.wire.model.elements.selectable import SelectableElement
from punt_lux.wire.model.elements.separator import SeparatorElement
from punt_lux.wire.model.elements.slider import SliderElement
from punt_lux.wire.model.elements.spinner import SpinnerElement
from punt_lux.wire.model.elements.tab_bar import TabBarElement
from punt_lux.wire.model.elements.table import TableElement
from punt_lux.wire.model.elements.terminal import TerminalElement
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.elements.tree import TreeElement
from punt_lux.wire.model.elements.window import WindowElement

__all__ = ["Element"]

Element = (
    ImageElement
    | TextElement
    | ButtonElement
    | DialogElement
    | SeparatorElement
    | SliderElement
    | CheckboxElement
    | ComboElement
    | InputTextElement
    | InputNumberElement
    | RadioElement
    | ColorPickerElement
    | DrawElement
    | GroupElement
    | TabBarElement
    | CollapsingHeaderElement
    | WindowElement
    | SelectableElement
    | TreeElement
    | TableElement
    | PlotElement
    | ProgressElement
    | SpinnerElement
    | TerminalElement
    | MarkdownElement
    | ModalElement
    | LogElement
)
