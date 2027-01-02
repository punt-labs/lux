"""ColumnSizing — how a renderer's widget is sized inside a columns group."""

from __future__ import annotations

from collections.abc import Callable
from enum import Enum
from typing import ClassVar

from imgui_bundle import imgui

from punt_lux.display.live_context import LiveContext

__all__ = [
    "ColumnSized",
    "ColumnSizing",
]

_STRETCH_EMS = 16.0


class ColumnSizing(Enum):
    """How a columns group sizes the table column holding a widget.

    ``FIT`` is for a widget with a natural width of its own (a button, a
    checkbox): its column is only as wide as the widget. ``STRETCH`` is for a
    widget that fills whatever width it is given (a card, a plot, a table): the
    columns left over share the remaining width equally. ``FILL`` is ``STRETCH``
    for a widget that would otherwise take only part of its column: ImGui draws a
    combo at 65% of its column unless its width is set, so a combo with no label
    beside it is ``FILL`` and spans the column. ``OWN`` is for a widget painted
    at a width its sender chose (a drawing): beside a widget that stretches, and
    with room to spare, its column is that width and no more.
    """

    FIT = "fit"
    STRETCH = "stretch"
    FILL = "fill"
    OWN = "own"

    @classmethod
    def of(cls, renderer: object) -> ColumnSizing:
        """Return the sizing ``renderer`` declares; ``STRETCH`` when it declares none.

        A container renderer declares none and fills the width its column gives it.
        """
        if isinstance(renderer, ColumnSized):
            return renderer.column_sizing()
        return cls.STRETCH

    @property
    def min_ems(self) -> float:
        """Return the width, in text lines, a column of this sizing needs."""
        return _MIN_EMS[self]

    @classmethod
    def min_ems_of(cls, renderer: object) -> float:
        """Return the width, in text lines, a content-fit frame gives ``renderer``."""
        if isinstance(renderer, ColumnSized):
            return renderer.min_width_ems()
        return cls.STRETCH.min_ems

    @classmethod
    def answers(cls, renderer: object) -> tuple[ColumnSizing, float, float]:
        """Return ``renderer``'s sizing, width need and floor, each asked once.

        The need and the floor are in text lines. This runs for every child on
        every frame, so it tests for a plain class: a protocol check is slow
        enough to show in the frame time.
        """
        if isinstance(renderer, ColumnSized):
            return (renderer.column_sizing(), *renderer.column_widths())
        return cls.STRETCH, _STRETCH_EMS, _STRETCH_EMS

    @staticmethod
    def ems(pixels: float) -> float:
        """Return pixels of painted width in text lines."""
        return pixels / imgui.get_text_line_height()

    @staticmethod
    def content_ems(need: Callable[[], float]) -> float:
        """Return the width, in text lines, of content that ``need`` measures.

        Never below a readable column. A tile's columns are shared out by the
        layout, not sized by content, so there ``need`` is not asked.
        """
        if LiveContext().is_in_tile:
            return _STRETCH_EMS
        return max(_STRETCH_EMS, need())

    @classmethod
    def for_label(cls, label: str) -> ColumnSizing:
        """Return ``STRETCH`` for a widget with a label beside it, else ``FILL``."""
        return cls.STRETCH if label else cls.FILL


_MIN_EMS = {
    ColumnSizing.FIT: 0.0,
    ColumnSizing.STRETCH: _STRETCH_EMS,
    ColumnSizing.FILL: _STRETCH_EMS,
    ColumnSizing.OWN: _STRETCH_EMS,
}


class ColumnSized:
    """Mixin answering how a columns group sizes a renderer's column.

    A kind with a natural width of its own overrides ``_COLUMN_SIZING``; one
    that measures its content overrides ``min_width_ems``; one that can be cut
    below that width overrides ``column_widths``.
    """

    __slots__ = ()
    _COLUMN_SIZING: ClassVar[ColumnSizing] = ColumnSizing.STRETCH

    def column_sizing(self) -> ColumnSizing:
        """Return how a columns group sizes this widget's column."""
        return self._COLUMN_SIZING

    def min_width_ems(self) -> float:
        """Return the width, in text lines, this widget's column needs.

        A fitted widget carries its own width, so it asks for none. A widget
        that fills its column has no natural width, so it asks for a readable
        default.
        """
        return self.column_sizing().min_ems

    def column_widths(self) -> tuple[float, float]:
        """Return the need and the floor: the whole need unless it can be cut."""
        need = self.min_width_ems()
        return need, need
