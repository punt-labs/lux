"""``TableLook`` — how a table is drawn, apart from what it holds.

The grid's render flags, column widths, alignment and colour, and the lines to
reserve below its scroll region are one concern: they shape the painted grid and
carry no row data or selection. ``TableLook`` owns them as one immutable value
and owns the validated replacement of any one of them, so a patch of a look
field is a single operation instead of one setter per field.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Self

from punt_lux.wire.model.elements.table_flags import TableFlags
from punt_lux.wire.model.elements.table_style import TableStyle
from punt_lux.wire.model.elements.table_wire import TableWire

__all__ = ["TableLook"]


@dataclass(frozen=True, slots=True)
class TableLook:
    """A table's render flags, column widths, style, and scroll reserve."""

    flags: TableFlags = field(default_factory=TableFlags)
    column_widths: tuple[float, ...] = ()
    style: TableStyle = field(default_factory=TableStyle)
    scroll_reserve_lines: int = 0
    # Ids of the rows of a wider dataset this table shows a filtered part of; a
    # cell style may name any of them, so it can outlive the filter hiding its row.
    dataset_ids: frozenset[str] = frozenset()

    def patched(self, name: str, value: object) -> Self:
        """Return a copy with the field ``name`` replaced from a wire value.

        ``flags`` takes a list of flag names; the style fields are validated by
        ``TableStyle``. A bad value raises ``ValueError`` and leaves this look
        untouched.
        """
        if name == "flags":
            return replace(
                self, flags=TableFlags.from_wire(TableWire.str_list(value, "flags"))
            )
        return replace(self, style=self.style.patched(name, value))

    def with_dataset_ids(self, row_ids: frozenset[str]) -> Self:
        """Return a copy that knows the rows of the wider dataset."""
        return replace(self, dataset_ids=row_ids)

    def with_cell_styles(self, value: object, shown_ids: frozenset[str]) -> Self:
        """Return a copy with ``cell_styles`` replaced from a wire value.

        Each style must name a row of ``shown_ids`` or of the wider dataset, checked
        now. A later change of the rows never re-checks: a styled row that goes
        absent leaves its style dormant. A bad value raises ``ValueError``.
        """
        look = self.patched("cell_styles", value)
        errors = look.style.unknown_rows(shown_ids | self.dataset_ids)
        if errors:
            raise ValueError(errors[0])
        return look
