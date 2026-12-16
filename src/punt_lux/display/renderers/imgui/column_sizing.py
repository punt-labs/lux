"""ColumnSizing — how a renderer's widget is sized inside a columns group."""

from __future__ import annotations

from enum import Enum
from typing import ClassVar, Protocol, runtime_checkable

__all__ = ["ColumnSizedRenderer", "ColumnSizing", "LeafColumnSizing"]


class ColumnSizing(Enum):
    """How a columns group sizes the table column holding a widget.

    ``FIT`` is for a widget with a natural width of its own (a button, a
    checkbox): its column is only as wide as the widget. ``STRETCH`` is for a
    widget that fills whatever width it is given (a card, a plot, a table): the
    columns left over share the remaining width equally. ``FILL`` is ``STRETCH``
    for a widget that would otherwise take only part of its column: ImGui draws a
    combo at 65% of its column unless its width is set, so a combo with no label
    beside it is ``FILL`` and spans the column.
    """

    FIT = "fit"
    STRETCH = "stretch"
    FILL = "fill"

    @classmethod
    def of(cls, renderer: object) -> ColumnSizing:
        """Return the sizing ``renderer`` declares; ``STRETCH`` when it declares none.

        A container renderer declares none and fills the width its column gives it.
        """
        if isinstance(renderer, ColumnSizedRenderer):
            return cls(renderer.column_sizing())
        return cls.STRETCH

    @classmethod
    def for_label(cls, label: str) -> ColumnSizing:
        """Return ``STRETCH`` for a widget with a label beside it, else ``FILL``."""
        return cls.STRETCH if label else cls.FILL


@runtime_checkable
class ColumnSizedRenderer(Protocol):
    """A renderer that declares how its widget is sized in a columns group."""

    def column_sizing(self) -> ColumnSizing: ...


class LeafColumnSizing:
    """Mixin giving a leaf renderer its kind's column sizing, ``STRETCH`` by default.

    A kind with a natural width of its own overrides ``_COLUMN_SIZING``.
    """

    __slots__ = ()
    _COLUMN_SIZING: ClassVar[ColumnSizing] = ColumnSizing.STRETCH

    def column_sizing(self) -> ColumnSizing:
        """Return how a columns group sizes this widget's column."""
        return self._COLUMN_SIZING
