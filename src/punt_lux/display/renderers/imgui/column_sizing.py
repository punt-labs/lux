"""ColumnSizing — how a renderer's widget is sized inside a columns group."""

from __future__ import annotations

from enum import Enum
from typing import ClassVar, Protocol, runtime_checkable

__all__ = [
    "ColumnSizedRenderer",
    "ColumnSizing",
    "LeafColumnSizing",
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
        if isinstance(renderer, ColumnSizedRenderer):
            return cls(renderer.column_sizing())
        return cls.STRETCH

    @property
    def min_ems(self) -> float:
        """Return the width, in text lines, a column of this sizing needs."""
        return _MIN_EMS[self]

    @classmethod
    def min_ems_of(cls, renderer: object) -> float:
        """Return the width, in text lines, a content-fit frame gives ``renderer``.

        A fitted widget carries its own width, so it asks for none. A widget
        that fills its column has no natural width, so it asks for a readable
        default. A container that knows its own need (a nested columns group)
        declares it.
        """
        if isinstance(renderer, _MinWidthRenderer):
            return renderer.min_width_ems()
        return cls.of(renderer).min_ems

    @classmethod
    def for_label(cls, label: str) -> ColumnSizing:
        """Return ``STRETCH`` for a widget with a label beside it, else ``FILL``."""
        return cls.STRETCH if label else cls.FILL


@runtime_checkable
class ColumnSizedRenderer(Protocol):
    """A renderer that declares how its widget is sized in a columns group."""

    def column_sizing(self) -> ColumnSizing: ...


_MIN_EMS = {
    ColumnSizing.FIT: 0.0,
    ColumnSizing.STRETCH: _STRETCH_EMS,
    ColumnSizing.FILL: _STRETCH_EMS,
    ColumnSizing.OWN: _STRETCH_EMS,
}


@runtime_checkable
class _MinWidthRenderer(Protocol):
    """A renderer that declares the width, in text lines, its column needs."""

    def min_width_ems(self) -> float: ...


class LeafColumnSizing:
    """Mixin giving a leaf renderer its kind's column sizing, ``STRETCH`` by default.

    A kind with a natural width of its own overrides ``_COLUMN_SIZING``.
    """

    __slots__ = ()
    _COLUMN_SIZING: ClassVar[ColumnSizing] = ColumnSizing.STRETCH

    def column_sizing(self) -> ColumnSizing:
        """Return how a columns group sizes this widget's column."""
        return self._COLUMN_SIZING
